#include "UnrealShim.h"

#include <filesystem>

namespace fs = std::filesystem;

void IFileManager::FindFiles(TArray<FString>& Out, const TCHAR* Pattern, bool bFiles, bool bDirs) const
{
	const fs::path Full(Pattern);
	const std::string Mask = Full.filename().string();
	const size_t Star = Mask.find('*');
	const std::string Prefix = Star == std::string::npos ? Mask : Mask.substr(0, Star);
	const std::string Suffix = Star == std::string::npos ? "" : Mask.substr(Star + 1);
	std::error_code Ec;
	std::vector<std::string> Names;
	for (const auto& Entry : fs::directory_iterator(Full.parent_path(), Ec))
	{
		const std::string Name = Entry.path().filename().string();
		if (Entry.is_directory() ? !bDirs : !bFiles) continue;
		if (Star == std::string::npos ? Name == Mask
			: Name.size() >= Prefix.size() + Suffix.size() && Name.compare(0, Prefix.size(), Prefix) == 0
				&& Name.compare(Name.size() - Suffix.size(), Suffix.size(), Suffix) == 0)
		{
			Names.push_back(Name);
		}
	}
	std::sort(Names.begin(), Names.end());
	for (const std::string& Name : Names) Out.Add(FString(Name));
}
void IFileManager::FindFiles(TArray<FString>& Out, const TCHAR* Directory, const TCHAR* Extension) const
{
	const FString Ext(Extension);
	const FString Mask = Ext.Contains("*") ? Ext : (Ext.StartsWith(".") ? FString("*") + Ext : FString("*.") + Ext);
	FindFiles(Out, *FPaths::Combine(FString(Directory), Mask), true, false);
}
bool FPaths::DirectoryExists(const FString& P) { return IFileManager::Get().DirectoryExists(*P); }
bool IFileManager::MakeDirectory(const TCHAR* Path, bool) const { std::error_code Ec; fs::create_directories(Path, Ec); return !Ec; }
bool IFileManager::DeleteDirectory(const TCHAR* Path, bool, bool) const { std::error_code Ec; fs::remove_all(Path, Ec); return !Ec; }
bool IFileManager::DirectoryExists(const TCHAR* Path) const { std::error_code Ec; return fs::is_directory(Path, Ec); }
bool IFileManager::IterateDirectoryStat(const TCHAR* Directory, TFunctionRef<bool(const TCHAR*, const FFileStatData&)> Visit) const
{
	std::error_code Ec;
	for (const auto& Entry : fs::directory_iterator(Directory, Ec))
	{
		FFileStatData Stat;
		Stat.bIsDirectory = Entry.is_directory(Ec);
		Stat.ModificationTime.Ticks = Entry.last_write_time(Ec).time_since_epoch().count();
		if (!Stat.bIsDirectory) Stat.FileSize = (int64)Entry.file_size(Ec);
		if (!Visit(Entry.path().c_str(), Stat)) return false;
	}
	return !Ec;
}

bool FJsonSerializer::Str(const char*& P, const char* E, std::string& Out)
{
	if (P >= E || *P != '"') return false;
	for (++P; P < E && *P != '"'; ++P)
	{
		if (*P != '\\')
		{
			const char* const From = P;
			while (P + 1 < E && P[1] != '"' && P[1] != '\\') ++P;
			Out.append(From, P + 1);
			continue;
		}
		if (++P >= E) return false;
		switch (*P)
		{
		case 'n': Out += '\n'; break;
		case 't': Out += '\t'; break;
		case 'r': Out += '\r'; break;
		case 'b': Out += '\b'; break;
		case 'f': Out += '\f'; break;
		case 'u':
		{
			if (E - P < 5) return false;
			const unsigned C = (unsigned)std::strtoul(std::string(P + 1, P + 5).c_str(), nullptr, 16);
			if (C < 0x80) Out += (char)C;
			else if (C < 0x800) { Out += (char)(0xC0 | (C >> 6)); Out += (char)(0x80 | (C & 63)); }
			else { Out += (char)(0xE0 | (C >> 12)); Out += (char)(0x80 | ((C >> 6) & 63)); Out += (char)(0x80 | (C & 63)); }
			P += 4;
			break;
		}
		default: Out += *P; break;
		}
	}
	if (P >= E) return false;
	++P;
	return true;
}

TSharedPtr<FJsonValue> FJsonSerializer::Parse(const char*& P, const char* E, FString& Error)
{
	Space(P, E);
	const auto Fail = [&Error](const char* Why) { Error = Why; return TSharedPtr<FJsonValue>(); };
	if (P >= E) return Fail("unexpected end of input");
	auto V = MakeShared<FJsonValue>();
	if (*P == '{')
	{
		V->Type = EJson::Object;
		V->O = MakeShared<FJsonObject>();
		++P;
		Space(P, E);
		if (P < E && *P == '}') { ++P; return V; }
		while (true)
		{
			Space(P, E);
			std::string Key;
			if (!Str(P, E, Key)) return Fail("bad key");
			Space(P, E);
			if (P >= E || *P++ != ':') return Fail("expected ':'");
			auto Child = Parse(P, E, Error);
			if (!Child.IsValid()) return Child;
			V->O->Values.Add(FString(Key), Child);
			Space(P, E);
			if (P < E && *P == ',') { ++P; continue; }
			if (P < E && *P == '}') { ++P; return V; }
			return Fail("expected ',' or '}'");
		}
	}
	if (*P == '[')
	{
		V->Type = EJson::Array;
		++P;
		Space(P, E);
		if (P < E && *P == ']') { ++P; return V; }
		while (true)
		{
			auto Child = Parse(P, E, Error);
			if (!Child.IsValid()) return Child;
			V->A.Add(Child);
			Space(P, E);
			if (P < E && *P == ',') { ++P; continue; }
			if (P < E && *P == ']') { ++P; return V; }
			return Fail("expected ',' or ']'");
		}
	}
	if (*P == '"')
	{
		std::string Text;
		if (!Str(P, E, Text)) return Fail("bad string");
		V->Type = EJson::String;
		V->S = FString(Text);
		return V;
	}
	const auto Word = [&P, E](const char* W) { const size_t N = std::strlen(W); if ((size_t)(E - P) < N || std::strncmp(P, W, N)) return false; P += N; return true; };
	if (Word("true")) { V->Type = EJson::Boolean; V->B = true; return V; }
	if (Word("false")) { V->Type = EJson::Boolean; return V; }
	if (Word("null")) return V;
	char* Stop = nullptr;
	V->N = std::strtod(P, &Stop);
	if (Stop == P) return Fail("bad token");
	P = Stop;
	V->Type = EJson::Number;
	return V;
}

void FJsonSerializer::WriteString(const std::string& In, std::string& Out)
{
	Out += '"';
	for (const char C : In)
	{
		if (C == '"' || C == '\\') { Out += '\\'; Out += C; }
		else if ((unsigned char)C < 0x20) { char B[8]; std::snprintf(B, sizeof(B), "\\u%04x", C); Out += B; }
		else Out += C;
	}
	Out += '"';
}

void FJsonSerializer::Write(const FJsonValue& V, std::string& Out)
{
	bool bFirst = true;
	const auto Comma = [&] { if (!bFirst) Out += ','; bFirst = false; };
	switch (V.Type)
	{
	case EJson::String: WriteString(V.S.S, Out); break;
	case EJson::Boolean: Out += V.B ? "true" : "false"; break;
	case EJson::Number: { char B[40]; std::snprintf(B, sizeof(B), "%.17g", V.N); Out += B; break; }
	case EJson::Array:
		Out += '[';
		for (const auto& X : V.A) { Comma(); if (X.IsValid()) Write(*X, Out); else Out += "null"; }
		Out += ']';
		break;
	case EJson::Object:
		Out += '{';
		if (V.O.IsValid()) for (const auto& P : V.O->Values)
		{
			Comma();
			WriteString(P.Key.S, Out);
			Out += ':';
			if (P.Value.IsValid()) Write(*P.Value, Out); else Out += "null";
		}
		Out += '}';
		break;
	default: Out += "null"; break;
	}
}
