#pragma once
#include <stdint.h>

int speech_loaded(int wake);
int prepare_speech(const char *path);
int transcribe(const char *path, const float *samples, int count, const char *language,
               const char *hint, char *out, int capacity, float *confidence, char *identified, float *wake_score);
void unload_speech(void);
