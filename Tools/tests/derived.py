"""What tests work out of large committed files (decoded pictures, blurred maps, parsed modules), kept between runs.

Only the material a check looks at is kept, never its outcome: the check itself runs every time.
"""

import pickle

import cxx


def kept(name, sources, make):
    """make(), or what it returned the last time out of the same sources (cxx.digest: paths count by their content).
    The sources have to include the modules make() runs and the versions of the libraries it computes with. There is one
    entry per name, so nothing piles up."""
    store = cxx.cache_dir("derived")
    if store is None:
        return make()
    path, key = store / f"{name}.pickle", cxx.digest("1", *sources)
    try:
        with open(path, "rb") as fp:
            if pickle.load(fp) == key:
                return pickle.load(fp)
    except (OSError, EOFError, ValueError, pickle.UnpicklingError):
        pass
    value = make()

    def write(tmp):
        with open(tmp, "wb") as fp:
            pickle.dump(key, fp)
            pickle.dump(value, fp, pickle.HIGHEST_PROTOCOL)
    try:
        cxx.publish(path, write)
    except OSError:                    # Windows: another run has it open
        pass
    return value
