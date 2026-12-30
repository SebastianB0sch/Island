// The functions of Tools/worldtest/kernel.cpp, handed over by address, and what Python knows about assets.
#pragma once
#include "WorldShim.h"
struct FShimKernel
{
	void* Scene = nullptr;
	void (*Rays)(void*, long long, const double*, const double*, const double*, const int32*, uint32, uint32, int32, double*, int32*, int32*, float*, int32*, uint8*) = nullptr;
	void (*Closest)(void*, long long, const double*, const double*, const float*, uint32, int32, double*, int32*, int32*, double*, double*) = nullptr;
	std::map<std::string, FBox> Meshes;
	std::map<std::string, float> Sounds;
};
extern FShimKernel GKernel;
