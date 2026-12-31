// The slow half of the reachability audit (navgrid.py, check_reachability.py) as a small C library for ctypes.
//
// Every function here has a numpy twin in navgrid.py / check_reachability.py that says what it means, and returns the
// same bits: the same double expressions in the same order (hence no fused multiply-add and no fast-math), and the
// sorted keys "column * ZK + height" are compared after the same rounding.  What differs is only the way there:
//
//   * columns are filled strip by strip (a few grid rows at a time), each column holding its merged solids as a short
//     list, so the span pieces of a region never exist all at once; strips are independent and run in threads;
//   * floors keep their height as whole millimetres (that is how the field rounds it) and find their neighbours through
//     a column index when asked, so that the 140 million columns round the bridges fit in memory.

#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <limits>
#include <memory>
#include <new>
#include <thread>
#include <vector>

#ifdef __GLIBC__
#include <malloc.h>
#include <sys/mman.h>
#endif

#ifdef _WIN32
#define API extern "C" __declspec(dllexport)
#else
#define API extern "C" __attribute__((visibility("default")))
#endif

using i64 = std::int64_t;
using i32 = std::int32_t;
using u32 = std::uint32_t;
using u16 = std::uint16_t;
using u8 = std::uint8_t;

namespace
{
constexpr double ZK = 4096.0;
constexpr double PI = 3.14159265358979323846;
constexpr double INF = std::numeric_limits<double>::infinity();

int thread_count()
{
    static const int n = std::max(1u, std::min(16u, std::thread::hardware_concurrency()));
    return n;
}

// fn(k) for k in [0, n), the next free k to the next free thread
template <class F> void parallel(i64 n, F fn, int threads = thread_count())
{
    threads = int(std::min<i64>(threads, n));
    if (threads <= 1)
    {
        for (i64 k = 0; k < n; ++k) fn(k);
        return;
    }
    std::atomic<i64> next{0};
    auto work = [&] { for (i64 k; (k = next++) < n;) fn(k); };
    std::vector<std::thread> pool;
    for (int t = 1; t < threads; ++t) pool.emplace_back(work);
    work();
    for (auto& t : pool) t.join();
}

// Freed memory goes back to the system: glibc would keep the strips of a large field, 2 GB for the one round the
// bridges
void give_back()
{
#ifdef __GLIBC__
    malloc_trim(0);
#endif
}

struct Free { void operator()(void* p) const { std::free(p); } };
template <class T> using Array = std::unique_ptr<T[], Free>;

// Not zeroed; in huge pages where the system hands those out on request, for most of a large array's cost is its page
// faults
template <class T> Array<T> raw(size_t n)
{
    const size_t bytes = std::max<size_t>(n, 1) * sizeof(T);
    void* p = nullptr;
#ifdef __GLIBC__
    constexpr size_t HUGE_PAGE = size_t(1) << 21;
    if (bytes >= 4 * HUGE_PAGE)
    {
        p = std::aligned_alloc(HUGE_PAGE, (bytes + HUGE_PAGE - 1) / HUGE_PAGE * HUGE_PAGE);
        if (p) madvise(p, bytes, MADV_HUGEPAGE);
    }
    else
#endif
        p = std::malloc(bytes);
    if (!p) throw std::bad_alloc();
    return Array<T>(static_cast<T*>(p));
}

// Bytes several threads may set to the same value
inline u8 peek(const u8& b) { return std::atomic_ref<u8>(const_cast<u8&>(b)).load(std::memory_order_relaxed); }
inline void poke(u8& b, u8 v) { std::atomic_ref<u8>(b).store(v, std::memory_order_relaxed); }

// Prefix sums over the columns: 2 bytes a column and a base for every 64
struct Index
{
    Array<u32> base;
    Array<u16> off;
    i64 cols = 0;

    void init(i64 n) { cols = n; off = raw<u16>(n + 1); off[n] = 0; }
    u32 operator()(i64 c) const { return base[c >> 6] + off[c]; }
    i64 total() const { return (*this)(cols); }

    // off holds counts -> sums
    bool sum(int threads)
    {
        const i64 blocks = (cols >> 6) + 1;
        base = raw<u32>(blocks);
        std::atomic<bool> ok{true};
        const i64 part = 4096;
        parallel((blocks + part - 1) / part, [&](i64 p) {
            for (i64 b = p * part; b < std::min(blocks, (p + 1) * part); ++b)
            {
                u32 s = 0;
                for (i64 c = b << 6, e = std::min(cols + 1, (b + 1) << 6); c < e; ++c)
                {
                    const u32 k = off[c];
                    if (s > 65535) ok = false;
                    off[c] = u16(s);
                    s += k;
                }
                base[b] = s;
            }
        }, threads);
        i64 s = 0;
        for (i64 b = 0; b < blocks; ++b) { const u32 k = base[b]; base[b] = u32(s); s += k; }
        return ok && s < i64(0xFFFFFFFF);
    }
};

// "Within step" for two floors, in millimetres where that is certain and in the doubles of navgrid.py where it is not
struct Step
{
    double s;                   // max step + 1 mm
    i32 sure, never;            // |difference| up to sure is a step, from never on it is not

    explicit Step(double step) : s(step + 1e-3)
    {
        sure = i32(std::floor(s * 1000.0)) - 1;
        never = i32(std::ceil(s * 1000.0)) + 1;
    }
    // key(c, a) >= c * ZK + (z - s)
    bool above_low(i64 c, i32 a, i32 z) const
    {
        const i32 d = z - a;
        if (d <= sure) return true;
        if (d >= never) return false;
        return double(c) * ZK + a / 1000.0 >= double(c) * ZK + (z / 1000.0 - s);
    }
    bool below_high(i32 a, i32 z) const
    {
        const i32 d = a - z;
        if (d <= sure) return true;
        if (d >= never) return false;
        return a / 1000.0 <= z / 1000.0 + s;
    }
};

constexpr int DI[4] = {1, -1, 0, 0}, DJ[4] = {0, 0, 1, -1};

struct Spot { u32 col, floor; };

struct Field
{
    i64 nx = 0, ny = 0, cols = 0, n = 0, ns = 0;
    double cs = 0, radius = 0, height = 0, step = 0;
    int gap = 1;                            // furthest column a hole is bridged to (see _bridge_gaps)
    int threads = 1;
    Index sc, fc;                           // first solid / floor of a column
    Array<float> bot;           // solids
    Array<i32> top;
    Array<i32> z;               // floors
    Array<std::int8_t> src;
    // Open ground, most of the island, is dealt with 32 columns at a time: a tile of a row is smooth when it and the
    // columns round it hold one floor each, all within the agent's step.  Then every floor k of it has just the
    // neighbours next to it, k - 1, k + 1 and the same places of the rows above and below, and is theirs.
    static constexpr i64 TILE = 32;
    i64 tiles = 0;                          // per row
    Array<u8> smooth;
    Array<u8> near;             // see find_near
    int rounds = 0;

    i64 tile_end(i64 b) const { return std::min(nx, (b + 1) * TILE); }
    bool one_each(i64 c, i64 e) const
    {
        const u32 first = fc(c);
        if (fc(e) - first != e - c) return false;
        u32 bad = 0;
        for (i64 k = c; k < e; ++k) bad |= (fc(k) - first) ^ u32(k - c);
        return !bad;
    }
    void find_smooth()
    {
        tiles = (nx + TILE - 1) / TILE;
        smooth = raw<u8>(tiles * ny);
        const i32 sure = Step(step).sure;
        parallel(ny, [&](i64 j) {
            for (i64 b = 0; b < tiles; ++b)
            {
                const i64 c = b * TILE + j * nx, e = tile_end(b) + j * nx, w = e - c;
                u8& out = smooth[b + j * tiles];
                out = 0;
                if (j == 0 || j == ny - 1 || b == 0 || e == (j + 1) * nx) continue;
                if (!one_each(c - 1, e + 1) || !one_each(c - nx, e - nx) || !one_each(c + nx, e + nx)) continue;
                const i32 *h = &z[fc(c)], *up = &z[fc(c + nx)], *down = &z[fc(c - nx)];
                i32 worst = 0;
                for (i64 k = 0; k < w; ++k)
                    worst = std::max({worst, std::abs(h[k] - up[k]), std::abs(h[k] - down[k]), std::abs(h[k] - h[k - 1])});
                out = std::max(worst, std::abs(h[w] - h[w - 1])) <= sure;
            }
        }, threads);
    }

    // the floor a step away in column c, -1: none (Field.neighbours)
    i64 direct(i64 c, i32 h, const Step& st) const
    {
        const u32 e = fc(c + 1);
        for (u32 k = fc(c); k < e; ++k)
        {
            if (!st.above_low(c, z[k], h)) continue;
            if (!st.below_high(z[k], h)) return -1;
            if (k + 1 < e)
            {
                const i32 a = std::abs(z[k + 1] - h), b = std::abs(z[k] - h);
                if (a < b || (a == b && std::fabs(z[k + 1] / 1000.0 - h / 1000.0) < std::fabs(z[k] / 1000.0 - h / 1000.0)))
                    return k + 1;
            }
            return k;
        }
        return -1;
    }
    // ... and across a hole (Field._bridge_gaps)
    i64 across(i64 c, i32 h, const Step& st) const
    {
        const u32 e = fc(c + 1);
        for (u32 k = fc(c); k < e; ++k)
            if (st.above_low(c, z[k], h)) return st.below_high(z[k], h) ? i64(k) : -1;
        return -1;
    }
    // neighbour of a floor of column (i, j) in direction d; its column in to
    i64 link(i64 i, i64 j, i32 h, int d, const Step& st, bool bridge, i64& to) const
    {
        i64 a = i + DI[d], b = j + DJ[d];
        if (a < 0 || a >= nx || b < 0 || b >= ny) return -1;
        to = a + b * nx;
        i64 k = direct(to, h, st);
        if (k >= 0 || !bridge) return k;
        for (int m = 2; m <= gap; ++m)
        {
            a += DI[d];
            b += DJ[d];
            if (a < 0 || a >= nx || b < 0 || b >= ny) return -1;
            to = a + b * nx;
            if ((k = across(to, h, st)) >= 0) return k;
        }
        return -1;
    }
    i64 column_of(i64 floor) const
    {
        i64 lo = 0, hi = cols;              // last column whose first floor is <= floor
        while (hi - lo > 1)
        {
            const i64 m = (lo + hi) / 2;
            (fc(m) <= floor ? lo : hi) = m;
        }
        return lo;
    }
    double ceiling(i64 c, i64 floor) const
    {
        const u32 e = sc(c + 1);
        for (u32 k = sc(c); k < e; ++k)
            if (top[k] == z[floor]) return k + 1 < e ? double(bot[k + 1]) : INF;
        return INF;
    }
};

// ---------------------------------------------------------------------------------------------------- rasteriser
struct Node { float lo, hi; i32 score, next; };                 // one solid of a column so far; next: -1 last, -2 empty
struct Piece { i32 col; float lo, hi; i32 score; };

inline i32 score_of(float hi, bool walk, int src)
{
    constexpr double even = 6755399441055744.0;                     // 1.5 * 2^52: adding it rounds half to even
    return i32((double(hi) * 1000.0 + even) - even) * 8 | (i32(walk) << 2) | src;
}

// Some rows of the grid while they are filled.  Pieces are merged as they come; that gives the solids of the sorted
// run in Field.__init__ unless a gap is within rounding of the merge gap: there the running top of navgrid.py carries
// the rounding of "top + column rank * 8192".  Such columns (doubt) are drawn again as plain pieces, which are sorted
// and merged in navgrid.py's way once the ranks are known.
struct Strip
{
    const i64 nx;
    const double gap, tol;
    i64 j0 = 0, j1 = 0;
    std::vector<Node> cell, more;
    std::vector<Piece> pieces;
    std::vector<u8> doubt;                  // per column
    std::vector<i32> left;                  // doubtful columns (of any row) left of each x cell
    bool exact = false, close = false;

    Strip(i64 nx, double gap, double tol) : nx(nx), gap(gap), tol(tol) {}

    void begin(i64 a, i64 b)
    {
        j0 = a;
        j1 = b;
        exact = close = false;
        more.clear();
        pieces.clear();
        cell.assign((b - a) * nx, Node{0, 0, 0, -2});
        doubt.assign((b - a) * nx, 0);
        left.assign(nx + 1, 0);
    }

    void doubtful(i64 c)
    {
        close = true;
        doubt[c] = 1;
        left[c % nx + 1] = 1;
    }
    // from here on only the doubtful columns are drawn
    void again()
    {
        exact = true;
        for (i64 i = 0; i < nx; ++i) left[i + 1] += left[i];
    }
    // whether a doubtful column lies between these x cells
    bool touches(double lo, double hi) const
    {
        const i64 a = i64(std::min(double(nx), std::max(0.0, std::floor(lo) - 1.0)));
        const i64 b = i64(std::max(double(a), std::min(double(nx), std::floor(hi) + 2.0)));
        return left[b] > left[a];
    }

    void add(i64 i, i64 j, float lo, float hi, bool walk, int src)
    {
        const i64 c = i + (j - j0) * nx;
        const i32 score = score_of(hi, walk, src);
        if (exact)
        {
            if (doubt[c]) pieces.push_back({i32(c), lo, hi, score});
            return;
        }
        Node& n = cell[c];
        if (n.next == -2)
        {
            n = {lo, hi, score, -1};
            return;
        }
        if (n.next == -1 && lo - (n.hi + gap) < -tol && n.lo - (hi + gap) < -tol)
        {
            n.lo = std::min(n.lo, lo);
            n.hi = std::max(n.hi, hi);
            n.score = std::max(n.score, score);
            return;
        }
        if (insert(n, {lo, hi, score, -1})) doubtful(c);
    }

    // Into the ascending list that starts in the cell; true when it hung on a gap too close to call
    bool insert(Node& head, Node p)
    {
        bool unsure = false;
        auto apart = [&](const Node& low, const Node& high) {
            const double d = high.lo - (low.hi + gap);
            unsure |= std::fabs(d) <= tol;
            return d > 0;
        };
        i32 at = -1;                                                 // -1: the head
        Node* q = &head;
        while (apart(*q, p))
        {
            if (q->next == -1)
            {
                q->next = i32(more.size());
                more.push_back(p);
                return unsure;
            }
            at = q->next;
            q = &more[at];
        }
        if (apart(p, *q))                                            // before q: takes its place
        {
            p.next = i32(more.size());
            more.push_back(Node(*q));
            (at < 0 ? head : more[at]) = p;
            return unsure;
        }
        q->lo = std::min(q->lo, p.lo);
        q->hi = std::max(q->hi, p.hi);
        q->score = std::max(q->score, p.score);
        while (q->next != -1 && !apart(*q, more[q->next]))
        {
            const Node& n = more[q->next];
            q->hi = std::max(q->hi, n.hi);
            q->score = std::max(q->score, n.score);
            q->next = n.next;
        }
        return unsure;
    }
};

struct Raster
{
    const double* tris;
    const std::int8_t* src;
    double org[3];
    i64 nx, ny;
    double cs, inv, half, cos_slope;

    i64 cell_of(double x) const
    {
        const double q = x * inv;
        i64 k = i64(q);
        if (q < double(k)) --k;
        const double f = q - double(k);
        return f > 1e-6 && f < 1.0 - 1e-6 ? k : i64(std::floor(x / cs));
    }

    // navgrid._segments for the pieces that fall into the strip
    void segment(Strip& s, const double* p, const double* q, bool walk, int cls) const
    {
        const double dx = q[0] - p[0], dy = q[1] - p[1], dz = q[2] - p[2];
        const double pad = 1e-6, y0 = double(s.j0) * cs - pad, y1 = double(s.j1) * cs + pad, x1 = double(nx) * cs + pad;
        if (std::max(p[1], q[1]) < y0 || std::min(p[1], q[1]) > y1) return;
        if (std::max(p[0], q[0]) < -pad || std::min(p[0], q[0]) > x1) return;
        const double n = dx * dx + dy * dy < half * half * 0.999999 ? 1.0         // most slices
            : std::max(1.0, std::ceil(std::hypot(dx, dy) / half));
        double from = 0.0, to = n;
        auto clip = [&](double start, double run, double lo, double hi) {
            if (std::fabs(run) <= 1e-9) return;
            const double u = (lo - start) / run * n, w = (hi - start) / run * n;
            from = std::max(from, std::min(u, w) - 2.0);
            to = std::min(to, std::max(u, w) + 2.0);
        };
        if (n > 8)
        {
            clip(p[1], dy, y0, y1);
            clip(p[0], dx, -pad, x1);
        }
        const i64 a = i64(from), b = i64(to);                        // only what can touch the strip
        double t1 = double(a) / n;
        for (i64 k = a; k < b; ++k)
        {
            const double t0 = t1;
            t1 = double(k + 1) / n;
            const double tm = (t0 + t1) * 0.5;
            const i64 j = cell_of(p[1] + dy * tm);
            if (j < s.j0 || j >= s.j1) continue;
            const i64 i = cell_of(p[0] + dx * tm);
            if (i < 0 || i >= nx) continue;
            const double za = p[2] + dz * t0, zb = p[2] + dz * t1;
            s.add(i, j, float(std::min(za, zb)), float(std::max(za, zb)), walk, cls);
        }
    }

    void draw(Strip& s, i64 t) const
    {
        double v[3][3];
        for (int c = 0; c < 9; ++c) v[c / 3][c % 3] = tris[t * 9 + c] - org[c % 3];
        const int cls = src[t];
        const double ex = v[1][0] - v[0][0], ey = v[1][1] - v[0][1], ez = v[1][2] - v[0][2];
        const double fx = v[2][0] - v[0][0], fy = v[2][1] - v[0][1], fz = v[2][2] - v[0][2];
        double n[3] = {ey * fz - ez * fy, ez * fx - ex * fz, ex * fy - ey * fx};
        const double area2 = std::sqrt(n[0] * n[0] + n[1] * n[1] + n[2] * n[2]);
        if (!(area2 > 1e-10)) return;
        for (double& x : n) x /= area2;
        if (std::fabs(n[2]) < 0.2) steep(s, v, n, cls);
        else flat(s, v, n, n[2] >= cos_slope, cls);
    }

    // cell centres inside the projection, and the edges
    void flat(Strip& s, const double (*v)[3], const double* n, bool walk, int cls) const
    {
        const double *a = v[0], *b = v[1], *c = v[2];
        const i64 i0 = i64(std::max(std::ceil(std::min({a[0], b[0], c[0]}) / cs - 0.5), 0.0));
        const i64 i1 = i64(std::min(std::floor(std::max({a[0], b[0], c[0]}) / cs - 0.5), double(nx - 1)));
        const i64 j0 = std::max(s.j0, i64(std::max(std::ceil(std::min({a[1], b[1], c[1]}) / cs - 0.5), 0.0)));
        const i64 j1 = std::min(s.j1 - 1, i64(std::min(std::floor(std::max({a[1], b[1], c[1]}) / cs - 0.5), double(ny - 1))));
        const double gx = -n[0] / n[2], gy = -n[1] / n[2], sign = n[2] > 0 ? 1.0 : -1.0;
        const double d = half * (std::fabs(gx) + std::fabs(gy)), eps = -1e-9;
        const double* corner[4] = {a, b, c, a};
        for (i64 j = j0; j <= j1 && i0 <= i1; ++j)
        {
            const double py = (double(j) + 0.5) * cs;
            // Each edge test is monotone along the row, in rounded arithmetic too: the row inside is one run, whose
            // ends are estimated and then settled with the test itself.
            i64 lo = i0, hi = i1;
            for (int e = 0; e < 3 && lo <= hi; ++e)
            {
                const double *p = corner[e], *q = corner[e + 1];
                const double dx = q[0] - p[0], dy = q[1] - p[1], first = dx * (py - p[1]);
                auto in = [&](i64 i) { return (first - dy * ((double(i) + 0.5) * cs - p[0])) * sign >= eps; };
                if (dy == 0.0)
                {
                    if (!in(lo)) hi = lo - 1;
                    continue;
                }
                const double at = (first / dy + p[0]) / cs - 0.5;
                i64 k = i64(std::floor(std::max(double(lo) - 1.0, std::min(double(hi) + 1.0, at))));
                if (dy * sign > 0)                                   // true on the left: the last i that is in
                {
                    k = std::max(lo - 1, std::min(hi, k));
                    while (k < hi && in(k + 1)) ++k;
                    while (k >= lo && !in(k)) --k;
                    hi = k;
                }
                else
                {
                    k = std::max(lo, std::min(hi + 1, k));
                    while (k > lo && in(k - 1)) --k;
                    while (k <= hi && !in(k)) ++k;
                    lo = k;
                }
            }
            const double yterm = gy * (py - a[1]);
            for (i64 i = lo; i <= hi; ++i)
            {
                const double z = a[2] + gx * ((double(i) + 0.5) * cs - a[0]) + yterm;
                s.add(i, j, float(z - d), float(walk ? z : z + d), walk, cls);
            }
        }
        for (int e = 0; e < 3; ++e) segment(s, corner[e], corner[e + 1], walk, cls);
    }

    // vertical slices every half cell along the wall
    void steep(Strip& s, const double (*v)[3], const double* n, int cls) const
    {
        const double h = std::hypot(n[0], n[1]), ux = -n[1] / h, uy = n[0] / h;
        const double* p[3] = {v[0], v[1], v[2]};
        double at[3];
        for (int k = 0; k < 3; ++k) at[k] = p[k][0] * ux + p[k][1] * uy;
        for (int k = 1; k < 3; ++k)                                  // a stable sort: vertical edges tie
            for (int m = k; m > 0 && at[m] < at[m - 1]; --m)
            {
                std::swap(at[m], at[m - 1]);
                std::swap(p[m], p[m - 1]);
            }
        const double *a = p[0], *m = p[1], *c = p[2];
        const double span = std::max(at[2] - at[0], 1e-9), count = std::max(1.0, std::ceil(span / half));
        const double d1 = std::max(at[1] - at[0], 1e-9), d2 = std::max(at[2] - at[1], 1e-9);
        // all of a slice lies at one place along the wall: only those within the strip's shadow on that line matter
        const double xs[2] = {0.0, double(nx) * cs}, ys[2] = {double(s.j0) * cs, double(s.j1) * cs};
        double near = INF, far = -INF;
        for (int k = 0; k < 4; ++k)
        {
            const double u = xs[k & 1] * ux + ys[k >> 1] * uy;
            near = std::min(near, u);
            far = std::max(far, u);
        }
        const double k0 = std::max(0.0, std::floor((near - at[0]) / span * count) - 2.0);
        const double k1 = std::min(count, std::ceil((far - at[0]) / span * count) + 2.0);
        for (double k = k0; k < k1; ++k)
        {
            const double sk = at[0] + (k + 0.5) / count * span, tl = (sk - at[0]) / span;
            const bool low = sk < at[1];
            const double u = low ? (sk - at[0]) / d1 : (sk - at[1]) / d2;
            const double *f = low ? a : m, *g = low ? m : c;
            double from[3], to[3];
            for (int x = 0; x < 3; ++x)
            {
                from[x] = a[x] + (c[x] - a[x]) * tl;
                to[x] = f[x] + (g[x] - f[x]) * u;
            }
            segment(s, from, to, false, cls);
        }
        segment(s, a, m, false, cls);
        segment(s, m, c, false, cls);
        segment(s, a, c, false, cls);
    }
};

struct Solids
{
    Array<float> bot;
    Array<i32> top, z;
    Array<std::int8_t> src;
    i64 solids = 0, floors = 0;
    i64 used = 0;                           // columns that hold anything

    void make(i64 n)
    {
        bot = raw<float>(n);
        top = raw<i32>(n);
        z = raw<i32>(n);
        src = raw<std::int8_t>(n);
    }
    void push(float lo, i32 score)
    {
        bot[solids] = lo;
        top[solids++] = score;
    }

    std::vector<Piece> pieces;              // of the doubtful columns, sorted ...
    std::vector<i64> rank;                  // ... and how many columns of the strip before each of them hold anything
};

// ---------------------------------------------------------------------------------------------------- triangles
struct Soup
{
    double lo[3], hi[3];
    std::vector<double> v;
    std::vector<std::int8_t> cls;
    std::vector<i32> id;
    // plan bins of the triangles' boxes, for select()
    double bin = 0;
    i64 bx = 0, by = 0;
    std::vector<u32> start, item;

    i64 size() const { return i64(cls.size()); }

    static bool meets(const double* t, const double* lo, const double* hi)
    {
        for (int c = 0; c < 3; ++c)
            if (!(std::max({t[c], t[3 + c], t[6 + c]}) >= lo[c] && std::min({t[c], t[3 + c], t[6 + c]}) <= hi[c])) return false;
        return true;
    }

    i64 add(const double* t, i64 n, double scale, bool scaled, double c, double s, const double* pos, int k, int name)
    {
        const i64 had = size();
        double o[9];
        for (i64 m = 0; m < n; ++m, t += 9)
        {
            for (int p = 0; p < 9; p += 3)
            {
                const double x = scaled ? t[p] * scale : t[p], y = scaled ? t[p + 1] * scale : t[p + 1];
                o[p] = (x * c - y * s) + pos[0];
                o[p + 1] = (x * s + y * c) + pos[1];
                o[p + 2] = (scaled ? t[p + 2] * scale : t[p + 2]) + pos[2];
            }
            if (!meets(o, lo, hi)) continue;
            v.insert(v.end(), o, o + 9);
            cls.push_back(std::int8_t(k));
            id.push_back(name);
        }
        return size() - had;
    }

    i64 bin_of(double x, double from, i64 n) const { return i64(std::min(double(n - 1), std::max(0.0, (x - from) / bin))); }

    template <class F> void bins(const double* t, F fn) const
    {
        const i64 a = bin_of(std::min({t[0], t[3], t[6]}), lo[0], bx), b = bin_of(std::max({t[0], t[3], t[6]}), lo[0], bx);
        const i64 c = bin_of(std::min({t[1], t[4], t[7]}), lo[1], by), d = bin_of(std::max({t[1], t[4], t[7]}), lo[1], by);
        for (i64 j = c; j <= d; ++j)
            for (i64 i = a; i <= b; ++i) fn(i + j * bx);
    }

    void prepare()
    {
        if (bin > 0) return;
        bin = std::max(2.0, std::sqrt((hi[0] - lo[0]) * (hi[1] - lo[1]) / 1e6));
        bx = i64((hi[0] - lo[0]) / bin) + 1;
        by = i64((hi[1] - lo[1]) / bin) + 1;
        start.assign(bx * by + 1, 0);
        for (i64 t = 0; t < size(); ++t) bins(&v[t * 9], [&](i64 b) { ++start[b + 1]; });
        for (i64 b = 0; b < bx * by; ++b) start[b + 1] += start[b];
        item.resize(start.back());
        std::vector<u32> at(start.begin(), start.end() - 1);
        for (i64 t = 0; t < size(); ++t) bins(&v[t * 9], [&](i64 b) { item[at[b]++] = u32(t); });
    }

    std::vector<i64> select(const double* a, const double* b)
    {
        prepare();
        std::vector<i64> out;
        const i64 i0 = bin_of(a[0], lo[0], bx), i1 = bin_of(b[0], lo[0], bx);
        const i64 j0 = bin_of(a[1], lo[1], by), j1 = bin_of(b[1], lo[1], by);
        for (i64 j = j0; j <= j1; ++j)
            for (i64 i = i0; i <= i1; ++i)
                for (u32 k = start[i + j * bx]; k < start[i + j * bx + 1]; ++k)
                    if (meets(&v[i64(item[k]) * 9], a, b)) out.push_back(item[k]);
        std::sort(out.begin(), out.end());
        out.erase(std::unique(out.begin(), out.end()), out.end());
        return out;
    }
};

// ---------------------------------------------------------------------------------------------------- relaxed flood
// A set of floors with O(1) "which one of the set": a bit per floor and a count per 64
struct Rank
{
    std::vector<std::uint64_t> bits;
    std::vector<u32> before;

    void build(i64 n, const std::vector<Spot>& spots)
    {
        bits.assign(n / 64 + 1, 0);
        before.resize(bits.size());
        for (const Spot& s : spots) bits[s.floor >> 6] |= std::uint64_t(1) << (s.floor & 63);
        u32 s = 0;
        for (size_t k = 0; k < bits.size(); ++k)
        {
            before[k] = s;
            s += u32(count(bits[k]));
        }
    }
    static int count(std::uint64_t x)
    {
        x -= (x >> 1) & 0x5555555555555555ull;
        x = (x & 0x3333333333333333ull) + ((x >> 2) & 0x3333333333333333ull);
        return int((((x + (x >> 4)) & 0x0F0F0F0F0F0F0F0Full) * 0x0101010101010101ull) >> 56);
    }
    i64 find(i64 f) const
    {
        const std::uint64_t w = bits[f >> 6], b = std::uint64_t(1) << (f & 63);
        return w & b ? i64(before[f >> 6]) + count(w & (b - 1)) : -1;
    }
};

// Labels 0 .. n-1 in order of each set's lowest floor for the floors in `spots` (ascending), joined along +x and +y
i32 label(const Field& f, const std::vector<Spot>& spots, std::vector<i32>& out)
{
    Rank rank;
    rank.build(f.n, spots);
    const Step st(f.step);
    std::vector<i32> up(spots.size());
    for (size_t k = 0; k < up.size(); ++k) up[k] = i32(k);
    auto root = [&](i32 k) { while (up[k] != k) k = up[k] = up[up[k]]; return k; };
    for (size_t k = 0; k < spots.size(); ++k)
    {
        const i64 i = spots[k].col % f.nx, j = spots[k].col / f.nx;
        for (int d = 0; d < 4; d += 2)
        {
            i64 c;
            const i64 g = f.link(i, j, f.z[spots[k].floor], d, st, true, c);
            const i64 m = g < 0 ? -1 : rank.find(g);
            if (m < 0) continue;
            const i32 a = root(i32(k)), b = root(i32(m));
            if (a != b) up[std::max(a, b)] = std::min(a, b);
        }
    }
    out.resize(spots.size());
    i32 count = 0;
    for (size_t k = 0; k < spots.size(); ++k)
    {
        const i32 r = root(i32(k));
        out[k] = r == i32(k) ? count++ : out[r];
    }
    return count;
}

struct Relaxed
{
    Rank rank;                              // the floors the relaxed envelope adds ...
    std::vector<u32> parent;                // ... and where each of them, in ascending order, was reached from
    std::vector<i64> count;                 // floors per sheet of standable ones
    std::vector<i64> first;                 // ... and the shallowest of them
    std::vector<i32> depth;
};

struct Claim { u32 floor, col, from; i32 dir; };

// The rows of the grid in blocks for parallel work on floors; fn(first row, last row, block)
inline i64 block_rows(const Field& f) { return std::min<i64>(64, f.ny / (f.threads * 4) + 1); }
inline i64 row_blocks(const Field& f) { return (f.ny + block_rows(f) - 1) / block_rows(f); }
template <class F> void by_rows(const Field& f, F fn)
{
    const i64 rows = block_rows(f);
    parallel(row_blocks(f), [&](i64 p) { fn(p * rows, std::min(f.ny, (p + 1) * rows), p); }, f.threads);
}

template <class F> void each_floor(const Field& f, i64 i0, i64 i1, i64 j, F fn)
{
    u32 k = f.fc(i0 + j * f.nx);
    for (i64 i = i0; i < i1; ++i)
        for (const u32 e = f.fc(i + j * f.nx + 1); k < e; ++k) fn(i, j, k);
}
template <class F> void each_floor(const Field& f, i64 j0, i64 j1, F fn)
{
    for (i64 j = j0; j < j1; ++j) each_floor(f, 0, f.nx, j, fn);
}
// fn(first column, last column, row, smooth)
template <class F> void each_tile(const Field& f, i64 j0, i64 j1, F fn)
{
    for (i64 j = j0; j < j1; ++j)
        for (i64 b = 0; b < f.tiles; ++b) fn(b * f.TILE, f.tile_end(b), j, f.smooth[b + j * f.tiles] != 0);
}

// ---------------------------------------------------------------------------------------------------- connectivity
// The floors of a mask as sets joined by their links, each named by its lowest floor
struct Sets
{
    Array<u32> up;
    std::vector<std::pair<u32, u32>> oneway;    // links that are not returned, when they are kept apart

    u32 root(u32 k)
    {
        while (up[k] != k) k = up[k] = up[up[k]];
        return k;
    }
    void join(u32 a, u32 b)
    {
        a = root(a);
        b = root(b);
        if (a != b) up[std::max(a, b)] = std::min(a, b);
    }

    // mutual: join only what is linked both ways and list the other links (a flood follows links, one way);
    // else join every link along +x and +y, as Field.components does
    void build(const Field& f, const u8* mask, bool mutual)
    {
        up = raw<u32>(f.n);
        const Step st(f.step);
        using Pairs = std::vector<std::pair<u32, u32>>;
        std::vector<Pairs> cross(row_blocks(f)), single(row_blocks(f));
        by_rows(f, [&](i64 j0, i64 j1, i64 part) {
            for (u32 k = f.fc(j0 * f.nx), e = f.fc(j1 * f.nx); k < e; ++k) up[k] = k;
            // links that leave the block wait until every block is done
            auto link = [&](u32 k, u32 g, i64 j) {
                if (j >= j0 && j < j1) join(k, g);
                else cross[part].push_back({k, g});
            };
            each_tile(f, j0, j1, [&](i64 i0, i64 i1, i64 j, bool smooth) {
                if (smooth)
                {
                    const u32 k = f.fc(i0 + j * f.nx), above = f.fc(i0 + (j + 1) * f.nx), w = u32(i1 - i0);
                    u8 full = 1, over = 1;
                    for (u32 m = 0; m < w; ++m)
                    {
                        full &= mask[k + m];
                        over &= mask[above + m];
                    }
                    if (full)
                    {
                        u32 r = root(k);
                        for (u32 m = 1; m < w; ++m)
                            if (up[k + m] == k + m) up[k + m] = r;
                            else                                     // joined to the row below already
                            {
                                join(r, k + m);
                                r = root(r);
                            }
                        if (mask[k + w]) join(k, k + w);
                        if (over && f.smooth[i0 / f.TILE + (j + 1) * f.tiles]) link(k, above, j + 1);
                        else
                            for (u32 m = 0; m < w; ++m)
                                if (mask[above + m]) link(k + m, above + m, j + 1);
                        return;
                    }
                    for (u32 m = 0; m < w; ++m)
                    {
                        if (!mask[k + m]) continue;
                        if (mask[k + m + 1]) join(k + m, k + m + 1);
                        if (mask[above + m]) link(k + m, above + m, j + 1);
                    }
                    return;
                }
                each_floor(f, i0, i1, j, [&](i64 i, i64, u32 k) {
                    if (!mask[k]) return;
                    for (int d = 0; d < 4; d += mutual ? 1 : 2)
                    {
                        i64 c, back;
                        const i64 g = f.link(i, j, f.z[k], d, st, true, c);
                        if (g < 0 || !mask[g]) continue;
                        if (mutual && f.link(c % f.nx, c / f.nx, f.z[g], d ^ 1, st, true, back) != i64(k))
                            single[part].push_back({k, u32(g)});
                        else if (d % 2 == 0) link(k, u32(g), c / f.nx);
                    }
                });
            });
        });
        for (const Pairs& p : cross)
            for (const auto& [a, b] : p) join(a, b);
        for (const Pairs& p : single) oneway.insert(oneway.end(), p.begin(), p.end());
    }
};

// Sets seen for everything the seeds lead to over the floors of mask
void spread(const Field& f, const std::vector<u32>& seeds, const u8* mask, u8* seen)
{
    Sets sets;
    sets.build(f, mask, true);
    for (auto& [a, b] : sets.oneway)
    {
        a = sets.root(a);
        b = sets.root(b);
    }
    std::sort(sets.oneway.begin(), sets.oneway.end());
    sets.oneway.erase(std::unique(sets.oneway.begin(), sets.oneway.end()), sets.oneway.end());
    std::vector<u8> hit(f.n / 8 + 1, 0);                             // reached sets, by their lowest floor
    std::vector<u32> todo;
    auto reach = [&](u32 r) {
        if (hit[r >> 3] >> (r & 7) & 1) return;
        hit[r >> 3] |= u8(1 << (r & 7));
        todo.push_back(r);
    };
    for (u32 s : seeds) reach(sets.root(s));
    while (!todo.empty())
    {
        const u32 r = todo.back();
        todo.pop_back();
        for (auto p = std::lower_bound(sets.oneway.begin(), sets.oneway.end(), std::pair<u32, u32>(r, 0));
             p != sets.oneway.end() && p->first == r; ++p) reach(p->second);
    }
    by_rows(f, [&](i64 j0, i64 j1, i64) {
        for (u32 k = f.fc(j0 * f.nx), e = f.fc(j1 * f.nx); k < e; ++k)
        {
            if (!mask[k]) continue;
            u32 r = k;                                               // no path halving: the blocks share the tree
            while (sets.up[r] != r) r = sets.up[r];
            if (hit[r >> 3] >> (r & 7) & 1) seen[k] = 1;
        }
    });
}
} // namespace

// ==================================================================================================== field
API void* field_build(const double* tris, const std::int8_t* src, i64 count, const double* origin, i64 nx, i64 ny,
                      double cs, double radius, double height, double step, double cos_slope, i32 gap, double merge_gap)
{
    auto f = std::make_unique<Field>();
    f->nx = nx;
    f->ny = ny;
    f->cols = nx * ny;
    f->cs = cs;
    f->radius = radius;
    f->height = height;
    f->step = step;
    f->gap = gap;
    if (f->cols >= i64(0xFFFFFFFF)) return nullptr;
    f->threads = f->cols > 100000 ? thread_count() : 1;           // a fine grid of a narrow spot is not worth it
    Raster r{tris, src, {origin[0], origin[1], origin[2]}, nx, ny, cs, 1.0 / cs, cs * 0.5, cos_slope};

    // which triangles touch which strip
    const i64 rows = std::max<i64>(4, std::min<i64>(f->threads > 1 ? 32 : ny, 150000 / nx + 1));
    const i64 strips = (ny + rows - 1) / rows;
    auto range = [&](i64 t, i64& a, i64& b) {
        const double* v = tris + t * 9;
        const double lo = std::min({v[1], v[4], v[7]}) - origin[1], hi = std::max({v[1], v[4], v[7]}) - origin[1];
        const double xlo = std::min({v[0], v[3], v[6]}) - origin[0], xhi = std::max({v[0], v[3], v[6]}) - origin[0];
        a = i64(std::max(0.0, std::floor((lo / cs - 1e-3) / double(rows))));
        b = i64(std::min(double(strips - 1), std::floor((hi / cs + 1e-3) / double(rows))));
        return a <= b && hi > -cs && xhi > -cs && xlo < double(nx + 1) * cs;
    };
    std::vector<i64> start(strips + 1, 0);
    for (i64 t = 0, a, b; t < count; ++t)
        if (range(t, a, b))
            for (i64 s = a; s <= b; ++s) ++start[s + 1];
    for (i64 s = 0; s < strips; ++s) start[s + 1] += start[s];
    std::vector<u32> item(start[strips]);
    {
        std::vector<i64> at(start.begin(), start.end() - 1);
        for (i64 t = 0, a, b; t < count; ++t)
            if (range(t, a, b))
                for (i64 s = a; s <= b; ++s) item[at[s]++] = u32(t);
    }

    f->sc.init(f->cols);
    f->fc.init(f->cols);
    std::vector<Solids> out(strips);
    std::vector<i64> used(strips + 1, 0);
    std::atomic<bool> tall{false};
    const double tol = std::ldexp(2.0 * ZK * double(f->cols + 2), -53) + 1e-12;

    // solids of one column in, floors and storage out
    auto close_column = [&](Solids& o, i64 c, i64 from) {
        const i64 e = o.solids, had = o.floors;
        for (i64 k = from; k < e; ++k)
        {
            const i32 score = o.top[k], mm = score >> 3;
            o.top[k] = mm;
            if (!((score >> 2) & 1)) continue;
            const double next = k + 1 < e ? double(o.bot[k + 1]) : INF;
            if (next - mm / 1000.0 < height - 1e-3) continue;
            o.z[o.floors] = mm;
            o.src[o.floors++] = std::int8_t(score & 3);
        }
        f->sc.off[c] = u16(e - from);
        f->fc.off[c] = u16(o.floors - had);
    };
    auto fill = [&](Strip& s, i64 k) {
        s.begin(k * rows, std::min(ny, (k + 1) * rows));
        for (i64 m = start[k]; m < start[k + 1]; ++m) r.draw(s, item[m]);
        Solids& o = out[k];
        const i64 base = s.j0 * nx, width = (s.j1 - s.j0) * nx;
        o.make(width + i64(s.more.size()));
        for (i64 c = 0; c < width; ++c)
        {
            const Node* n = &s.cell[c];
            const i64 from = o.solids;
            if (s.close && s.doubt[c]) o.rank.push_back(o.used);
            if (n->next != -2)
            {
                ++o.used;
                for (;;)
                {
                    if (double(n->hi) >= ZK - 8) tall = true;
                    o.push(n->lo, n->score);
                    if (n->next < 0) break;
                    n = &s.more[n->next];
                }
            }
            close_column(o, base + c, from);
        }
        if (!s.close) return;
        s.again();
        for (i64 m = start[k]; m < start[k + 1]; ++m)
        {
            const double* v = tris + i64(item[m]) * 9;
            if (s.touches((std::min({v[0], v[3], v[6]}) - origin[0]) / cs, (std::max({v[0], v[3], v[6]}) - origin[0]) / cs))
                r.draw(s, item[m]);
        }
        std::sort(s.pieces.begin(), s.pieces.end(), [](const Piece& a, const Piece& b) {
            return a.col != b.col ? a.col < b.col : a.lo < b.lo;
        });
        o.pieces.assign(s.pieces.begin(), s.pieces.end());
    };
    // the doubtful columns of a strip, whose first `before` occupied columns lie below it
    auto settle = [&](i64 k, i64 before) {
        Solids was = std::move(out[k]);
        Solids& o = out[k];
        o = Solids();
        const i64 base = k * rows * nx;
        o.make(was.solids + i64(was.pieces.size()));
        i64 solid = 0, floor = 0, at = 0;
        auto keep = [&](i64 c) {                                     // copies the columns before c
            i64 a = solid, b = floor;
            for (; at < c; ++at)
            {
                a += f->sc.off[base + at];
                b += f->fc.off[base + at];
            }
            std::copy(&was.bot[solid], &was.bot[a], &o.bot[o.solids]);
            std::copy(&was.top[solid], &was.top[a], &o.top[o.solids]);
            std::copy(&was.z[floor], &was.z[b], &o.z[o.floors]);
            std::copy(&was.src[floor], &was.src[b], &o.src[o.floors]);
            o.solids += a - solid;
            o.floors += b - floor;
            solid = a;
            floor = b;
        };
        size_t m = 0;
        for (const i64 rank : was.rank)
        {
            const i64 c = was.pieces[m].col;
            const double shift = double(before + rank) * (2 * ZK);
            keep(c);
            solid += f->sc.off[base + c];
            floor += f->fc.off[base + c];
            ++at;
            const i64 from = o.solids;
            double run = -INF;
            for (; m < was.pieces.size() && was.pieces[m].col == c; ++m)
            {
                const Piece& p = was.pieces[m];
                if (o.solids == from || double(p.lo) > (run - shift) + merge_gap) o.push(p.lo, p.score);
                else o.top[o.solids - 1] = std::max(o.top[o.solids - 1], p.score);
                run = std::max(run, double(p.hi) + shift);
            }
            close_column(o, base + c, from);
        }
        keep((std::min(ny, (k + 1) * rows) - k * rows) * nx);
    };
    {
        std::atomic<i64> next{0};
        parallel(f->threads, [&](i64) {                              // one buffer a thread
            Strip s(nx, merge_gap, tol);
            for (i64 k; (k = next++) < strips;) fill(s, k);
        }, f->threads);
        for (i64 k = 0; k < strips; ++k) used[k + 1] = used[k] + out[k].used;
        parallel(strips, [&](i64 k) { if (!out[k].rank.empty()) settle(k, used[k]); }, f->threads);
    }
    if (tall || !f->sc.sum(f->threads) || !f->fc.sum(f->threads)) return nullptr;
    f->ns = f->sc.total();
    f->n = f->fc.total();
    f->bot = raw<float>(f->ns);
    f->top = raw<i32>(f->ns);
    f->z = raw<i32>(f->n);
    f->src = raw<std::int8_t>(f->n);
    parallel(strips, [&](i64 k) {
        Solids o = std::move(out[k]);                                // freed as soon as it is copied
        const i64 a = f->sc(k * rows * nx), b = f->fc(k * rows * nx);
        std::copy_n(&o.bot[0], o.solids, &f->bot[a]);
        std::copy_n(&o.top[0], o.solids, &f->top[a]);
        std::copy_n(&o.z[0], o.floors, &f->z[b]);
        std::copy_n(&o.src[0], o.floors, &f->src[b]);
        o = Solids();
        if (k % 64 == 63) give_back();
    }, f->threads);
    f->find_smooth();
    if (strips >= 64) give_back();
    return f.release();
}

API void field_free(void* p) { delete static_cast<Field*>(p); }
API i64 field_floors(void* p) { return static_cast<Field*>(p)->n; }
API i64 field_solids(void* p) { return static_cast<Field*>(p)->ns; }
API double field_smooth(void* p)
{
    const Field& f = *static_cast<Field*>(p);
    return double(std::count(&f.smooth[0], &f.smooth[0] + f.tiles * f.ny, 1)) / double(f.tiles * f.ny);
}

// The arrays of the numpy field; a null pointer skips one
API void field_export(void* p, i64* scol, double* sbot, double* stop, i64* fcol, double* fz, double* fceil,
                      std::int8_t* fsrc)
{
    const Field& f = *static_cast<Field*>(p);
    if (fsrc) std::copy_n(&f.src[0], f.n, fsrc);
    if (!(scol || sbot || stop || fcol || fz || fceil)) return;
    by_rows(f, [&](i64 j0, i64 j1, i64) {
        for (i64 c = j0 * f.nx; c < j1 * f.nx; ++c)
        {
            for (u32 k = f.sc(c), e = f.sc(c + 1); k < e; ++k)
            {
                if (scol) scol[k] = c;
                if (sbot) sbot[k] = f.bot[k];
                if (stop) stop[k] = f.top[k] / 1000.0;
            }
            for (u32 k = f.fc(c), e = f.fc(c + 1); k < e; ++k)
            {
                if (fcol) fcol[k] = c;
                if (fz) fz[k] = f.z[k] / 1000.0;
                if (fceil) fceil[k] = f.ceiling(c, k);
            }
        }
    });
}

// Floors under a solid less than `limit` above them, leaving out source class `skip`
API void field_roofed(void* p, double limit, i32 skip, u8* out)
{
    const Field& f = *static_cast<Field*>(p);
    by_rows(f, [&](i64 j0, i64 j1, i64) {
        each_floor(f, j0, j1, [&](i64 i, i64 j, u32 k) {
            out[k] = f.src[k] != skip && f.ceiling(i + j * f.nx, k) - f.z[k] / 1000.0 < limit;
        });
    });
}

// Column, height and neighbours (4 rows of m) of some floors
API void field_take(void* p, const i64* idx, i64 m, i64* col, double* z, i64* nb)
{
    const Field& f = *static_cast<Field*>(p);
    const Step st(f.step);
    i64 c = 0;
    for (i64 k = 0; k < m; ++k)
    {
        const i64 g = idx[k];
        if (!(f.fc(c) <= g && g < f.fc(c + 1)))
        {
            i64 near = c;                                            // ascending lists stay close by
            for (int t = 0; t < 32 && near < f.cols && f.fc(near + 1) <= g; ++t) ++near;
            c = near < f.cols && f.fc(near) <= g && g < f.fc(near + 1) ? near : f.column_of(g);
        }
        if (col) col[k] = c;
        if (z) z[k] = f.z[g] / 1000.0;
        i64 to;
        for (int d = 0; nb && d < 4; ++d) nb[d * m + k] = f.link(c % f.nx, c / f.nx, f.z[g], d, st, true, to);
    }
}

// Field.neighbours(step), bridged or not
API void field_neighbours(void* p, double step, i32 bridge, i64* nb)
{
    const Field& f = *static_cast<Field*>(p);
    const Step st(step);
    by_rows(f, [&](i64 j0, i64 j1, i64) {
        each_floor(f, j0, j1, [&](i64 i, i64 j, u32 k) {
            i64 to;
            for (int d = 0; d < 4; ++d) nb[d * f.n + k] = f.link(i, j, f.z[k], d, st, bridge != 0, to);
        });
    });
}

// Floors with a missing direct neighbour
API void field_edge(void* p, u8* out)
{
    const Field& f = *static_cast<Field*>(p);
    const Step st(f.step);
    by_rows(f, [&](i64 j0, i64 j1, i64) {
        each_floor(f, j0, j1, [&](i64 i, i64 j, u32 k) {
            i64 to;
            bool all = true;
            for (int d = 0; all && d < 4; ++d) all = f.link(i, j, f.z[k], d, st, false, to) >= 0;
            out[k] = !all;
        });
    });
}

namespace
{
// Field.near: 0 for the inside of a sheet, else 1 + the number of links between a floor and the edge of the walkable
// sheet, up to `rounds` links
void find_near(Field& f, int rounds)
{
    if (f.near && f.rounds >= rounds) return;
    f.rounds = rounds;
    f.near = raw<u8>(f.n);
    u8* const near = f.near.get();
    const Step st(f.step);
    const i64 parts = row_blocks(f);
    std::vector<std::vector<Spot>> front(parts), fresh(parts);
    by_rows(f, [&](i64 j0, i64 j1, i64 part) {
        each_tile(f, j0, j1, [&](i64 i0, i64 i1, i64 j, bool smooth) {
            if (smooth)
            {
                std::memset(&near[f.fc(i0 + j * f.nx)], 0, i1 - i0);
                return;
            }
            each_floor(f, i0, i1, j, [&](i64 i, i64, u32 k) {
                i64 to;
                bool all = true;
                for (int d = 0; all && d < 4; ++d) all = f.link(i, j, f.z[k], d, st, false, to) >= 0;
                near[k] = !all;
                if (!all) front[part].push_back({u32(i + j * f.nx), k});
            });
        });
    });
    for (int round = 0; round < rounds; ++round)
    {
        parallel(parts, [&](i64 part) {
            auto mark = [&](i64 c, i64 k) {
                if (peek(near[k])) return;
                poke(near[k], u8(round + 2));
                fresh[part].push_back({u32(c), u32(k)});
            };
            for (const Spot& s : front[part])
            {
                const i64 i = s.col % f.nx, j = s.col / f.nx;
                for (int d = 0; d < 4; ++d)
                {
                    i64 to;
                    const i64 g = f.link(i, j, f.z[s.floor], d, st, true, to);
                    if (g >= 0) mark(to, g);
                    // floors that have this one as their neighbour (across a hole they are edges themselves)
                    const i64 a = i + DI[d], b = j + DJ[d];
                    if (a < 0 || a >= f.nx || b < 0 || b >= f.ny) continue;
                    const i64 c = a + b * f.nx;
                    for (u32 k = f.fc(c), e = f.fc(c + 1); k < e; ++k)
                        if (k != g && !peek(near[k]) && std::abs(f.z[k] - f.z[s.floor]) <= st.never &&
                            f.direct(s.col, f.z[k], st) == s.floor)
                            mark(c, k);
                }
            }
        }, f.threads);
        for (i64 part = 0; part < parts; ++part)
        {
            front[part].swap(fresh[part]);
            fresh[part].clear();
        }
    }
}
} // namespace

// Field.stand_mask(radius).  sure (or null): floors on which a wider body stands, which therefore need no test - less is
// in its way at any distance and nothing further out counts
API void field_stand(void* p, double radius, const u8* sure, u8* stand)
{
    Field& f = *static_cast<Field*>(p);
    if (f.n == 0) return;
    const double reach = std::max(radius - 0.5 * f.cs, 0.0) / f.cs;
    const i64 r = i64(std::floor(reach));
    struct Off { i64 di, dj, dc; double cap, lo, hi; };
    std::vector<Off> offs;
    for (i64 di = -r; di <= r; ++di)
        for (i64 dj = -r; dj <= r; ++dj)
            if ((di || dj) && double(di * di + dj * dj) <= reach * reach + 1e-9)
            {
                const double d = std::min(f.cs * std::hypot(double(di), double(dj)), radius);
                const double cap = radius - std::sqrt(std::max(radius * radius - d * d, 0.0));
                offs.push_back({di, dj, di + dj * f.nx, cap, f.step + cap + 1e-3, f.height - cap - 1e-3});
            }
    // nearest first: a wall is found sooner
    std::stable_sort(offs.begin(), offs.end(), [](const Off& a, const Off& b) { return a.cap < b.cap; });
    const Step st(f.step);
    const int rounds = int(std::ceil(1.5 * double(r))) + 1;

    std::memset(stand, 1, f.n);
    find_near(f, rounds);
    auto open = [&](u32 k) { return f.near[k] && f.near[k] <= rounds + 1 && !(sure && sure[k]); };
    // whether the solids at an offset reach into the body of a floor of column (i, j) at height h
    auto hits = [&](i64 i, i64 j, double h, const Off& o) {
        if (i + o.di < 0 || i + o.di >= f.nx || j + o.dj < 0 || j + o.dj >= f.ny) return false;
        const i64 c = i + j * f.nx + o.dc;
        // the last solid that starts below the head, and whether it rises above what can be stepped over
        const u32 b = f.sc(c);
        u32 e = f.sc(c + 1);
        const double up = h + o.hi;
        while (e > b)
        {
            const double bot = f.bot[e - 1];
            if (std::fabs(bot - up) > 1e-3 ? bot < up
                : double(c) * ZK + bot < double(c) * ZK + (h + f.height - o.cap - 1e-3)) break;
            --e;
        }
        return e > b && f.top[e - 1] / 1000.0 > h + f.step + o.cap + 1e-3;
    };
    // Trying every offset for every floor is slow, and nearly all of them are clear: take the floors of one height (to
    // 5 cm) in a block of columns together, mark the columns that could be in the way of any of them, and try only the
    // offsets where one is marked.
    struct Low { i32 h; u32 i, j, floor; };
    constexpr i32 BAND = 50;
    constexpr i64 BLOCK = 64;
    const i64 side = 2 * r + 1;
    std::vector<i32> at(side * side, -1);
    for (size_t m = 0; m < offs.size(); ++m) at[(offs[m].dj + r) * side + offs[m].di + r] = i32(m);
    const i64 across = (f.nx + BLOCK - 1) / BLOCK, blocks = across * ((f.ny + BLOCK - 1) / BLOCK);
    parallel(blocks, [&](i64 block) {
        std::vector<Low> todo;
        std::vector<std::uint64_t> marks;
        const i64 left = block % across * BLOCK, low_row = block / across * BLOCK;
        for (i64 j = low_row; j < std::min(f.ny, low_row + BLOCK); ++j)
            each_floor(f, left, std::min(f.nx, left + BLOCK), j, [&](i64 i, i64, u32 k) {
                if (open(k)) todo.push_back({i32(std::floor(f.z[k] / double(BAND))), u32(i), u32(j), k});
            });
        std::sort(todo.begin(), todo.end(), [](const Low& a, const Low& b) {
            return a.h != b.h ? a.h < b.h : a.floor < b.floor;
        });
        for (size_t a = 0, b; a < todo.size(); a = b)
        {
            i64 i0 = f.nx, i1 = 0, j0 = f.ny, j1 = 0;
            for (b = a; b < todo.size() && todo[b].h == todo[a].h; ++b)
            {
                i0 = std::min<i64>(i0, todo[b].i);
                i1 = std::max<i64>(i1, todo[b].i);
                j0 = std::min<i64>(j0, todo[b].j);
                j1 = std::max<i64>(j1, todo[b].j);
            }
            const i64 wide = i1 - i0 + side, deep = j1 - j0 + side;
            if (r > 31 || i64((b - a) * offs.size()) < 3 * wide * deep)          // 31: a row of offsets fits in 64 bits
            {
                for (size_t t = a; t < b; ++t)
                    for (const Off& o : offs)
                        if (hits(todo[t].i, todo[t].j, f.z[todo[t].floor] / 1000.0, o))
                        {
                            stand[todo[t].floor] = 0;
                            break;
                        }
                continue;
            }
            // bit (i - i0 + r) of row (j - j0 + r); a spare word at the end of each row
            const i64 words = wide / 64 + 2;
            marks.assign(words * deep, 0);
            const i32 low = i32(std::floor((todo[a].h * BAND / 1000.0 + f.step) * 1000.0)) - 1;
            const double head = (todo[a].h + 1) * BAND / 1000.0 + f.height;
            for (i64 j = std::max<i64>(0, j0 - r); j <= std::min(f.ny - 1, j1 + r); ++j)
            {
                std::uint64_t* row = &marks[(j - j0 + r) * words];
                const i64 from = std::max<i64>(0, i0 - r), to = std::min(f.nx - 1, i1 + r);
                u32 k = f.sc(from + j * f.nx);
                for (i64 i = from; i <= to; ++i)
                {
                    u8 any = 0;
                    for (const u32 e = f.sc(i + j * f.nx + 1); k < e; ++k) any |= u8(f.top[k] > low) & u8(f.bot[k] < head);
                    row[(i - i0 + r) >> 6] |= std::uint64_t(any) << ((i - i0 + r) & 63);
                }
            }
            for (size_t t = a; t < b; ++t)
            {
                const i64 i = todo[t].i, j = todo[t].j;
                const double h = f.z[todo[t].floor] / 1000.0;
                auto blocked = [&] {
                    for (i64 dj = 0; dj < side; ++dj)
                    {
                        const std::uint64_t* row = &marks[(j - j0 + dj) * words + ((i - i0) >> 6)];
                        const int shift = int((i - i0) & 63);
                        std::uint64_t w = shift ? row[0] >> shift | row[1] << (64 - shift) : row[0];
                        w &= (std::uint64_t(1) << side) - 1;
                        for (; w; w &= w - 1)
                        {
                            const i32 m = at[dj * side + Rank::count((w & (~w + 1)) - 1)];
                            if (m >= 0 && hits(i, j, h, offs[m])) return true;
                        }
                    }
                    return false;
                };
                if (blocked()) stand[todo[t].floor] = 0;
            }
        }
    }, f.threads);
}

// Field.snap
API i64 field_snap(void* p, double x, double y, double z, double reach, double dz, const u8* stand)
{
    const Field& f = *static_cast<Field*>(p);
    static double (*volatile power)(double, double) = std::pow;       // Python's ** 2, not x * x: ties hang on it
    const i64 r = i64(std::ceil(reach / f.cs)), ci = i64(std::floor(x / f.cs)), cj = i64(std::floor(y / f.cs));
    i64 best = -1;
    double cost = 0;
    const double limit = power(reach + f.cs, 2.0);
    for (i64 j = std::max<i64>(0, cj - r); j <= std::min(f.ny - 1, cj + r); ++j)
        for (i64 i = std::max<i64>(0, ci - r); i <= std::min(f.nx - 1, ci + r); ++i)
        {
            const double d2 = power((double(i) + 0.5) * f.cs - x, 2.0) + power((double(j) + 0.5) * f.cs - y, 2.0);
            if (d2 > limit) continue;
            const i64 c = i + j * f.nx;
            for (u32 k = f.fc(c), e = f.fc(c + 1); k < e; ++k)
            {
                const double h = f.z[k] / 1000.0;
                if (double(c) * ZK + h < double(c) * ZK + (z - dz)) continue;
                if (h > z + dz) break;
                if (stand && !stand[k]) continue;
                const double w = d2 + power(h - z, 2.0);
                if (best < 0 || w < cost)
                {
                    best = k;
                    cost = w;
                }
            }
        }
    return best;
}

// Floors within `reach` of (x, y) in plan and dz in height; returns how many (at most room are written)
API i64 field_window(void* p, double x, double y, double z, double reach2, double dz, i64* out, i64 room)
{
    const Field& f = *static_cast<Field*>(p);
    const double r = std::sqrt(reach2) + f.cs;
    const i64 i0 = std::max<i64>(0, i64(std::floor((x - r) / f.cs)));
    const i64 i1 = std::min(f.nx - 1, i64(std::floor((x + r) / f.cs)));
    const i64 j0 = std::max<i64>(0, i64(std::floor((y - r) / f.cs)));
    const i64 j1 = std::min(f.ny - 1, i64(std::floor((y + r) / f.cs)));
    i64 m = 0;
    for (i64 j = j0; j <= j1; ++j)
        for (i64 i = i0; i <= i1; ++i)
        {
            const double a = (double(i) + 0.5) * f.cs - x, b = (double(j) + 0.5) * f.cs - y;
            if (a * a + b * b > reach2) continue;
            for (u32 k = f.fc(i + j * f.nx), e = f.fc(i + j * f.nx + 1); k < e; ++k)
                if (std::fabs(f.z[k] / 1000.0 - z) <= dz)
                {
                    if (m < room) out[m] = k;
                    ++m;
                }
        }
    return m;
}

// Field.flood without parents.  With targets it stops as soon as all of them are seen (seen is then incomplete)
API void field_flood(void* p, const i64* seeds, i64 count, const u8* stand, u8* seen, const i64* targets, i64 wanted)
{
    const Field& f = *static_cast<Field*>(p);
    const Step st(f.step);
    const size_t many = size_t(std::max<i64>(20000, f.n / 50));
    size_t done = 0;
    std::vector<Spot> now, next;
    for (i64 k = 0; k < count; ++k)
        if (seeds[k] >= 0 && stand[seeds[k]])
        {
            seen[seeds[k]] = 1;
            now.push_back({u32(f.column_of(seeds[k])), u32(seeds[k])});
        }
    while (!now.empty())
    {
        if (wanted)
        {
            i64 left = 0;
            for (i64 k = 0; k < wanted; ++k) left += targets[k] >= 0 && !seen[targets[k]];
            if (!left) return;
        }
        for (const Spot& s : now)
        {
            const i64 i = s.col % f.nx, j = s.col / f.nx;
            for (int d = 0; d < 4; ++d)
            {
                i64 to;
                const i64 g = f.link(i, j, f.z[s.floor], d, st, true, to);
                if (g < 0 || seen[g] || !stand[g]) continue;
                seen[g] = 1;
                next.push_back({u32(to), u32(g)});
            }
        }
        now.swap(next);
        next.clear();
        if ((done += now.size()) < many) continue;
        // A large area: rather all of it at once, in parallel, than floor by floor.  Everything seen so far is done
        // with, but for the floors of the last level, which are its seeds.
        auto open = raw<u8>(f.n);
        by_rows(f, [&](i64 j0, i64 j1, i64) {
            for (u32 k = f.fc(j0 * f.nx), e = f.fc(j1 * f.nx); k < e; ++k) open[k] = stand[k] & (seen[k] ^ 1);
        });
        std::vector<u32> from;
        for (const Spot& s : now)
        {
            open[s.floor] = 1;
            from.push_back(s.floor);
        }
        return spread(f, from, open.get(), seen);
    }
}

// The lowest floor of the largest sheet (Field.sheets) of mask, -1: mask is empty
API i64 field_largest(void* p, const u8* mask)
{
    const Field& f = *static_cast<Field*>(p);
    Sets sets;
    sets.build(f, mask, false);
    std::vector<u32> count(f.n, 0);
    i64 best = -1;
    for (i64 k = 0, e; k < f.n; k = e)                               // neighbours mostly name the same floor
    {
        e = k + 1;
        if (!mask[k]) continue;
        const u32 name = sets.up[k];
        while (e < f.n && mask[e] && sets.up[e] == name) ++e;
        count[sets.root(name)] += u32(e - k);
    }
    for (i64 k = 0; k < f.n; ++k)
        if (count[k] && (best < 0 || count[k] > count[best])) best = k;
    return best;
}

// Field.sheets: the floors of mask (ascending) and their labels; returns the number of floors, sheets in *labels
API i64 field_sheets(void* p, const u8* mask, i64** idx, i32** lab, i32* labels)
{
    const Field& f = *static_cast<Field*>(p);
    std::vector<std::vector<Spot>> part(row_blocks(f));
    by_rows(f, [&](i64 j0, i64 j1, i64 k) {
        each_floor(f, j0, j1, [&](i64 i, i64 j, u32 g) { if (mask[g]) part[k].push_back({u32(i + j * f.nx), g}); });
    });
    std::vector<Spot> spots;
    for (auto& q : part) spots.insert(spots.end(), q.begin(), q.end());
    std::vector<i32> out;
    *labels = label(f, spots, out);
    *idx = new i64[spots.size() + 1];
    *lab = new i32[spots.size() + 1];
    for (size_t k = 0; k < spots.size(); ++k) (*idx)[k] = spots[k].floor;
    std::copy(out.begin(), out.end(), *lab);
    return i64(spots.size());
}
API void field_sheets_free(i64* idx, i32* lab) { delete[] idx; delete[] lab; }

// ---------------------------------------------------------------------------------------------------- relaxed flood
// navgrid.Relaxed: continue the flood `seen` over the floors `loose`, with steps up to `step` (0: the agent's own
// links).  seen is updated.
API void* relaxed_flood(void* p, u8* seen, const u8* loose, const u8* stand, double step)
{
    const Field& f = *static_cast<Field*>(p);
    const Step st(step > 0 ? step : f.step);
    const bool bridge = !(step > 0);
    auto out = std::make_unique<Relaxed>();
    // tiles with something left to reach, and then the tiles a link can come from
    std::vector<u8> fresh(f.tiles * f.ny, 0);
    by_rows(f, [&](i64 j0, i64 j1, i64) {
        each_tile(f, j0, j1, [&](i64 i0, i64 i1, i64 j, bool) {
            u8 any = 0;
            for (u32 k = f.fc(i0 + j * f.nx), e = f.fc(i1 + j * f.nx); k < e; ++k) any |= loose[k] & (seen[k] ^ 1);
            fresh[i0 / f.TILE + j * f.tiles] = any;
        });
    });
    auto reachable = [&](i64 b, i64 j) {
        const i64 side = (f.gap + f.TILE - 1) / f.TILE;
        for (i64 k = std::max<i64>(0, b - side); k <= std::min(f.tiles - 1, b + side); ++k)
            if (fresh[k + j * f.tiles]) return true;
        for (i64 k = std::max<i64>(0, j - f.gap); k <= std::min(f.ny - 1, j + f.gap); ++k)
            if (fresh[b + k * f.tiles]) return true;
        return false;
    };
    std::vector<std::vector<Claim>> part(row_blocks(f));
    by_rows(f, [&](i64 j0, i64 j1, i64 m) {
        each_tile(f, j0, j1, [&](i64 i0, i64 i1, i64 j, bool) {
            if (!reachable(i0 / f.TILE, j)) return;
            each_floor(f, i0, i1, j, [&](i64 i, i64, u32 k) {
                for (int d = 0; seen[k] && loose[k] && d < 4; ++d)
                {
                    i64 to;
                    const i64 g = f.link(i, j, f.z[k], d, st, bridge, to);
                    if (g >= 0 && loose[g] && !seen[g]) part[m].push_back({u32(g), u32(to), k, d});
                }
            });
        });
    });
    std::vector<Claim> claims;
    for (auto& c : part) claims.insert(claims.end(), c.begin(), c.end());
    // a floor belongs to the first direction, then the lowest floor, that reaches it
    std::sort(claims.begin(), claims.end(), [](const Claim& a, const Claim& b) {
        return a.floor != b.floor ? a.floor < b.floor : a.dir != b.dir ? a.dir < b.dir : a.from < b.from;
    });
    std::vector<Spot> spots;                                         // level by level, ascending in each
    std::vector<u32> parent;
    std::vector<size_t> level{0};                                    // where each level starts
    for (const Claim& c : claims)
        if (!seen[c.floor])
        {
            seen[c.floor] = 1;
            spots.push_back({c.col, c.floor});
            parent.push_back(c.from);
        }
    struct Move { Spot at; u32 from; };
    std::vector<Move> next;
    auto before = [](const Move& a, const Move& b) { return a.at.floor < b.at.floor; };
    while (spots.size() > level.back())
    {
        const size_t from = level.back(), to = spots.size();
        level.push_back(to);
        next.clear();
        for (int d = 0; d < 4; ++d)                                  // in that same order, so the first claim wins
        {
            const size_t had = next.size();
            for (size_t k = from; k < to; ++k)
            {
                const Spot s = spots[k];
                i64 c;
                const i64 g = f.link(s.col % f.nx, s.col / f.nx, f.z[s.floor], d, st, bridge, c);
                if (g < 0 || !loose[g] || seen[g]) continue;
                seen[g] = 1;
                next.push_back({{u32(c), u32(g)}, s.floor});
            }
            if (!std::is_sorted(next.begin() + had, next.end(), before)) std::sort(next.begin() + had, next.end(), before);
            std::inplace_merge(next.begin(), next.begin() + had, next.end(), before);
        }
        for (const Move& n : next)
        {
            spots.push_back(n.at);
            parent.push_back(n.from);
        }
    }
    out->rank.build(f.n, spots);
    out->parent.resize(spots.size());
    std::vector<u32> col(spots.size());
    std::vector<i32> deep(spots.size());
    for (size_t l = 0; l + 1 < level.size(); ++l)
        for (size_t k = level[l]; k < level[l + 1]; ++k)
        {
            const i64 at = out->rank.find(spots[k].floor);
            out->parent[at] = parent[k];
            col[at] = spots[k].col;
            deep[at] = i32(l) + 1;
        }
    std::vector<Spot> usable;                                        // the ones the agent can stand on, ascending
    std::vector<i32> depth;
    std::vector<Spot>().swap(spots);
    std::vector<u32>().swap(parent);
    for (size_t w = 0, at = 0; w < out->rank.bits.size(); ++w)
        for (std::uint64_t b = out->rank.bits[w]; b; b &= b - 1, ++at)
        {
            const u32 g = u32(w * 64 + Rank::count((b & (~b + 1)) - 1));
            if (!stand[g]) continue;
            usable.push_back({col[at], g});
            depth.push_back(deep[at]);
        }
    std::vector<i32> lab;
    const i32 n = label(f, usable, lab);
    out->count.assign(n, 0);
    out->first.assign(n, -1);
    out->depth.assign(n, 0);
    for (size_t k = 0; k < usable.size(); ++k)
    {
        const i32 l = lab[k];
        ++out->count[l];
        if (out->first[l] < 0 || depth[k] < out->depth[l])
        {
            out->first[l] = usable[k].floor;
            out->depth[l] = depth[k];
        }
    }
    return out.release();
}
API void relaxed_free(void* p) { delete static_cast<Relaxed*>(p); }
API i64 relaxed_count(void* p) { return i64(static_cast<Relaxed*>(p)->count.size()); }
API void relaxed_sheets(void* p, i64* count, i64* first, i64* depth)
{
    const Relaxed& r = *static_cast<Relaxed*>(p);
    std::copy(r.count.begin(), r.count.end(), count);
    std::copy(r.first.begin(), r.first.end(), first);
    std::copy(r.depth.begin(), r.depth.end(), depth);
}
// The floors from `floor` back to where the relaxed flood began, that starting floor last; returns their number
API i64 relaxed_route(void* p, i64 floor, i64* out, i64 room)
{
    const Relaxed& r = *static_cast<Relaxed*>(p);
    i64 m = 0;
    for (;;)
    {
        if (m < room) out[m] = floor;
        ++m;
        const i64 k = r.rank.find(floor);
        if (k < 0) return m;
        floor = r.parent[k];
    }
}

// ---------------------------------------------------------------------------------------------------- triangles
// check_reachability.World.gather, one mesh or one prop mesh at a time
API void* soup_new(const double* lo, const double* hi)
{
    auto s = new Soup;
    std::copy(lo, lo + 3, s->lo);
    std::copy(hi, hi + 3, s->hi);
    return s;
}
API void soup_free(void* p) { delete static_cast<Soup*>(p); }
API i64 soup_size(void* p) { return static_cast<Soup*>(p)->size(); }
API const double* soup_tris(void* p) { return static_cast<Soup*>(p)->v.data(); }
API const std::int8_t* soup_cls(void* p) { return static_cast<Soup*>(p)->cls.data(); }
API const i32* soup_ids(void* p) { return static_cast<Soup*>(p)->id.data(); }
API i64 soup_mesh(void* p, const double* tris, i64 n, double c, double s, const double* pos, i32 cls, i32 id)
{
    return static_cast<Soup*>(p)->add(tris, n, 1.0, false, c, s, pos, cls, id);
}
// items: [x, y, z, yaw, scale] in Unreal's frame
API i64 soup_props(void* p, const double* tris, i64 n, const double* items, i64 count, i32 cls, i32 id)
{
    i64 kept = 0;
    for (const double* it = items; it < items + count * 5; it += 5)
    {
        const double a = -it[3] * (PI / 180.0), pos[3] = {it[0] / 100.0, -it[1] / 100.0, it[2] / 100.0};
        kept += static_cast<Soup*>(p)->add(tris, n, it[4], true, std::cos(a), std::sin(a), pos, cls, id);
    }
    return kept;
}
API i64 soup_select(void* p, const double* lo, const double* hi, i64* out, i64 room)
{
    const std::vector<i64> found = static_cast<Soup*>(p)->select(lo, hi);
    std::copy(found.begin(), found.begin() + std::min<i64>(room, i64(found.size())), out);
    return i64(found.size());
}
// lowest and highest corner of a placed mesh, and the lowest / highest z of a list of triangles
API void mesh_bounds(const double* t, i64 n, double c, double s, const double* pos, double* lo, double* hi)
{
    for (int k = 0; k < 3; ++k) { lo[k] = INF; hi[k] = -INF; }
    for (const double* e = t + n * 9; t < e; t += 3)
    {
        const double q[3] = {(t[0] * c - t[1] * s) + pos[0], (t[0] * s + t[1] * c) + pos[1], t[2] + pos[2]};
        for (int k = 0; k < 3; ++k)
        {
            lo[k] = std::min(lo[k], q[k]);
            hi[k] = std::max(hi[k], q[k]);
        }
    }
}

// check_reachability.ray_hits
API double ray_hit(const double* o, const double* d, const double* t, i64 n, double tmax)
{
    double best = tmax;
    for (const double* e = t + n * 9; t < e; t += 9)
    {
        const double a[3] = {t[3] - t[0], t[4] - t[1], t[5] - t[2]}, b[3] = {t[6] - t[0], t[7] - t[1], t[8] - t[2]};
        const double p[3] = {d[1] * b[2] - d[2] * b[1], d[2] * b[0] - d[0] * b[2], d[0] * b[1] - d[1] * b[0]};
        const double det = a[0] * p[0] + a[1] * p[1] + a[2] * p[2];
        if (!(std::fabs(det) > 1e-12)) continue;
        const double inv = 1.0 / det, s[3] = {o[0] - t[0], o[1] - t[1], o[2] - t[2]};
        const double u = (s[0] * p[0] + s[1] * p[1] + s[2] * p[2]) * inv;
        if (!(u >= -1e-9)) continue;
        const double q[3] = {s[1] * a[2] - s[2] * a[1], s[2] * a[0] - s[0] * a[2], s[0] * a[1] - s[1] * a[0]};
        const double v = (q[0] * d[0] + q[1] * d[1] + q[2] * d[2]) * inv;
        if (!(v >= -1e-9 && u + v <= 1 + 1e-9)) continue;
        const double at = (b[0] * q[0] + b[1] * q[1] + b[2] * q[2]) * inv;
        if (at > 1e-6 && at < best) best = at;
    }
    return best;
}

// check_reachability.World.buried_floors for one prop mesh.  planes: [nx, ny, nz, d] of all parts, part k owning
// [start[k], start[k + 1]); box[k * 6] its lowest and highest corner; ext the furthest any part reaches
API void field_buried(void* p, const double* planes, const i64* start, const double* box, i64 parts, double ext,
                      const double* items, i64 count, const double* origin, u8* out)
{
    const Field& f = *static_cast<Field*>(p);
    std::vector<i64> use;
    for (const double* it = items; it < items + count * 5; it += 5)
    {
        const double sc = it[4], rr = ext * sc;
        use.clear();
        for (i64 k = 0; k < parts; ++k)
            if ((box[k * 6 + 5] - box[k * 6 + 2]) * sc >= f.height) use.push_back(k);
        if (use.empty()) continue;
        const double pos[3] = {it[0] / 100.0 - origin[0], -it[1] / 100.0 - origin[1], it[2] / 100.0 - origin[2]};
        const double a = it[3] * (PI / 180.0), c = std::cos(a), s = std::sin(a);
        // the square of navgrid.py, cut down to what the parts cover once turned (and a column all round)
        double lo[2] = {INF, INF}, hi[2] = {-INF, -INF};
        for (i64 k : use)
            for (int m = 0; m < 4; ++m)
            {
                const double x = box[k * 6 + (m & 1) * 3] * sc, y = box[k * 6 + 1 + (m >> 1) * 3] * sc;
                const double q[2] = {x * c + y * s, y * c - x * s};
                for (int d = 0; d < 2; ++d)
                {
                    lo[d] = std::min(lo[d], q[d] - 2 * f.cs);
                    hi[d] = std::max(hi[d], q[d] + 2 * f.cs);
                }
            }
        auto cell = [&](double x) { return i64(std::max(-1.0, std::min(1e9, x / f.cs))); };
        const i64 i0 = std::max<i64>(cell(pos[0] + std::max(-rr, lo[0])), 0);
        const i64 i1 = std::min(cell(pos[0] + std::min(rr, hi[0])) + 1, f.nx);
        const i64 j0 = std::max<i64>(cell(pos[1] + std::max(-rr, lo[1])), 0);
        const i64 j1 = std::min(cell(pos[1] + std::min(rr, hi[1])) + 1, f.ny);
        for (i64 j = j0; j < j1; ++j)
            for (i64 i = i0; i < i1; ++i)
                for (u32 g = f.fc(i + j * f.nx), e = f.fc(i + j * f.nx + 1); g < e; ++g)
                {
                    if (out[g]) continue;
                    const double x = (double(i) + 0.5) * f.cs - pos[0], y = (double(j) + 0.5) * f.cs - pos[1];
                    const double q[3] = {(x * c - y * s) / sc, (x * s + y * c) / sc, (f.z[g] / 1000.0 + 0.05 - pos[2]) / sc};
                    for (i64 k : use)
                    {
                        bool in = true;
                        for (i64 m = start[k]; in && m < start[k + 1]; ++m)
                        {
                            const double* n = planes + m * 4;
                            in = q[0] * n[0] + q[1] * n[1] + q[2] * n[2] - n[3] < -1e-3;
                        }
                        if (in) { out[g] = 1; break; }
                    }
                }
    }
}
