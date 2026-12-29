#include "../core/Bridge.h"
#include <whisper.h>
#include <ggml-backend.h>
#include <stdio.h>
#include <string.h>

// One instance per model, accessed from a single recognition queue.
static struct whisper_context *engines[2];
static void quiet(enum ggml_log_level level, const char *text, void *data) {
    if (level == GGML_LOG_LEVEL_ERROR) fputs(text, stderr);
}

int prepare_speech(const char *path) {
    int wake = strstr(path, "tiny.en.bin") != NULL;
    if (engines[wake]) return 0;
    whisper_log_set(quiet, NULL);
    ggml_backend_load_all();
    if (!ggml_backend_dev_by_type(GGML_BACKEND_DEVICE_TYPE_CPU)) return -1;
    if (!engines[wake]) {
        struct whisper_context_params conf = whisper_context_default_params();
        conf.use_gpu = !wake;
        engines[wake] = whisper_init_from_file_with_params(path, conf);
    }
    return engines[wake] ? 0 : -1;
}

int transcribe(const char *path, const float *samples, int count, const char *language,
               const char *hint, char *out, int capacity, float *confidence, char *identified, float *wake_score) {
    int wake = strstr(path, "tiny.en.bin") != NULL;
    if (prepare_speech(path)) return -1;
    struct whisper_context *c = engines[wake];
    if (!c) return -1;

    struct whisper_full_params p = whisper_full_default_params(WHISPER_SAMPLING_GREEDY);
    p.print_progress = p.print_realtime = p.print_timestamps = p.print_special = false;
    p.no_context = p.no_timestamps = true;
    p.suppress_blank = true;
    p.language = language;
    p.initial_prompt = hint;
    p.n_threads = wake ? 2 : 4;
    p.greedy.best_of = 1;
    p.temperature_inc = 0;
    if (wake) {
        p.audio_ctx = 384;
        p.max_tokens = 12;
    }

    if (whisper_full(c, p, samples, count)) return -2;
    int id = whisper_full_lang_id(c);
    snprintf(identified, 16, "%s", id >= 0 ? whisper_lang_str(id) : "?");

    int n = 0, used = 0;
    float sum = 0;
    int bytes = 0;
    const char *prev_seg = NULL;
    if (wake_score) *wake_score = 0;

    for (int i = 0; i < whisper_full_n_segments(c); i++) {
        if (whisper_full_get_segment_no_speech_prob(c, i) > .8) continue;
        const char *seg_text = whisper_full_get_segment_text(c, i);
        if (!seg_text) continue;
        if (prev_seg && strcmp(prev_seg, seg_text) == 0) continue;
        prev_seg = seg_text;

        int size = snprintf(out + used, capacity - used, "%s", seg_text);
        if (size < 0 || size >= capacity - used) return -2;
        used += size;

        for (int j = 0; j < whisper_full_n_tokens(c, i); j++) {
            if (whisper_full_get_token_id(c, i, j) >= whisper_token_eot(c)) continue;
            sum += whisper_full_get_token_p(c, i, j);
            n++;
            bytes += strlen(whisper_full_get_token_text(c, i, j));
            if (wake_score && !*wake_score && bytes <= used && bytes <= 28) {
                char prefix[30] = {0};
                memcpy(prefix, out, bytes);
                if (strcasestr(prefix, "mitra") || strcasestr(prefix, "mithra") || strstr(prefix, "మిత్ర"))
                    *wake_score = sum / n;
            }
        }
    }
    *confidence = n ? sum / n : 0;
    return used;
}

int speech_loaded(int wake) { return engines[wake != 0] != NULL; }

void unload_speech(void) {
    for (int i = 0; i < 2; i++) {
        if (engines[i]) whisper_free(engines[i]);
        engines[i] = NULL;
    }
}
