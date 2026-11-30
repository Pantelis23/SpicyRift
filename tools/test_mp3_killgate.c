// tools/test_mp3_killgate.c -- Kill-gate comparing pure-KernRift mp3_decoder.kr against libmpg123
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <math.h>
#include <time.h>
#include <dlfcn.h>

extern void     kr_mp3_init(uint64_t dec);
extern uint64_t kr_mp3_decode_frame(uint64_t dec, uint64_t mp3_ptr, uint64_t mp3_len, uint64_t pcm_out, uint64_t out_consumed);
extern uint64_t kr_mp3_sample_rate(uint64_t dec);
extern uint64_t kr_mp3_channels(uint64_t dec);

typedef struct mpg123_handle_struct mpg123_handle;
static int (*p_init)(void);
static mpg123_handle *(*p_new)(const char*, int*);
static int (*p_open)(mpg123_handle*, const char*);
static int (*p_getfmt)(mpg123_handle*, long*, int*, int*);
static int (*p_fmtnone)(mpg123_handle*);
static int (*p_fmt)(mpg123_handle*, long, int, int);
static int (*p_read)(mpg123_handle*, unsigned char*, size_t, size_t*);
static int (*p_close)(mpg123_handle*);
static void (*p_del)(mpg123_handle*);

static int16_t *decode_ref(const char *path, size_t *out_frames) {
    void *h = dlopen("libmpg123.so.0", RTLD_LAZY);
    p_init = dlsym(h, "mpg123_init"); p_new = dlsym(h, "mpg123_new");
    p_open = dlsym(h, "mpg123_open"); p_getfmt = dlsym(h, "mpg123_getformat");
    p_fmtnone = dlsym(h, "mpg123_format_none"); p_fmt = dlsym(h, "mpg123_format");
    p_read = dlsym(h, "mpg123_read"); p_close = dlsym(h, "mpg123_close"); p_del = dlsym(h, "mpg123_delete");
    p_init();
    int err = 0;
    mpg123_handle *mh = p_new(NULL, &err);
    p_open(mh, path);
    long rate = 44100; int ch = 2, enc = 0;
    p_getfmt(mh, &rate, &ch, &enc);
    p_fmtnone(mh); p_fmt(mh, rate, 2, 0xd0);
    size_t cap = 44100 * 2 * 30, cnt = 0;
    int16_t *buf = malloc(cap * 2);
    unsigned char tmp[16384]; size_t done = 0;
    while (cnt < 44100 * 2 * 10) { // first 10 seconds
        int r = p_read(mh, tmp, sizeof(tmp), &done);
        if (done > 0) {
            size_t s = done / 2;
            if (cnt + s > cap) { cap *= 2; buf = realloc(buf, cap * 2); }
            memcpy(buf + cnt, tmp, s * 2);
            cnt += s;
        }
        if (r == -12 || (r != 0 && r != -11)) break;
    }
    p_close(mh); p_del(mh);
    *out_frames = cnt / 2;
    return buf;
}

int main(int argc, char **argv) {
    const char *path = argc > 1 ? argv[1] : "tracks/01_Bare_Metal.mp3";
    FILE *f = fopen(path, "rb");
    if (!f) { perror("fopen"); return 1; }
    fseek(f, 0, SEEK_END); long fsz = ftell(f); fseek(f, 0, SEEK_SET);
    uint8_t *mp3 = malloc((size_t)fsz);
    if (fread(mp3, 1, (size_t)fsz, f) != (size_t)fsz) return 1;
    fclose(f);

    static uint8_t dec[65536] __attribute__((aligned(64)));
    kr_mp3_init((uint64_t)(uintptr_t)dec);

    size_t kr_cap = 44100 * 2 * 12, kr_frames = 0;
    int16_t *kr_pcm = calloc(kr_cap, 2);

    struct timespec t0, t1;
    clock_gettime(CLOCK_MONOTONIC, &t0);
    uint64_t pos = 0;
    int n_mp3_frames = 0;
    while (pos < (uint64_t)fsz && kr_frames < 44100 * 10) {
        uint64_t consumed = 0;
        uint64_t got = kr_mp3_decode_frame(
            (uint64_t)(uintptr_t)dec,
            (uint64_t)(uintptr_t)(mp3 + pos),
            (uint64_t)fsz - pos,
            (uint64_t)(uintptr_t)(kr_pcm + kr_frames * 2),
            (uint64_t)(uintptr_t)&consumed
        );
        if (consumed == 0) break;
        pos += consumed;
        if (got > 0) { kr_frames += got; n_mp3_frames++; }
    }
    clock_gettime(CLOCK_MONOTONIC, &t1);
    double elapsed_ms = (t1.tv_sec - t0.tv_sec) * 1000.0 + (t1.tv_nsec - t0.tv_nsec) / 1e6;

    size_t ref_frames = 0;
    int16_t *ref_pcm = decode_ref(path, &ref_frames);

    printf("KernRift decoded %d MP3 frames (%zu stereo samples, %llu Hz, %llu ch) in %.1f ms\n",
           n_mp3_frames, kr_frames,
           (unsigned long long)kr_mp3_sample_rate((uint64_t)(uintptr_t)dec),
           (unsigned long long)kr_mp3_channels((uint64_t)(uintptr_t)dec),
           elapsed_ms);

    // Search best alignment offset in [-2500, +2500] frames (encoder delay / Xing frame skip)
    int best_off = 0;
    double best_corr = -1e9;
    double best_snr = -1e9;
    size_t test_start = 44100 * 2; // 2s into track (past intro/delay)
    size_t test_len   = 44100 * 3; // 3s comparison window
    if (test_start + test_len + 3000 > kr_frames) test_len = kr_frames / 3;
    if (test_start + test_len + 3000 > ref_frames) test_len = ref_frames / 3;

    for (int off = -2500; off <= 2500; off++) {
        double dot = 0, n1 = 0, n2 = 0;
        // Coarse step 16 for speed
        for (size_t i = 0; i < test_len; i += 16) {
            double a = (double)kr_pcm[(test_start + i) * 2];
            double b = (double)ref_pcm[(size_t)((int64_t)(test_start + i) + off) * 2];
            dot += a * b; n1 += a * a; n2 += b * b;
        }
        double corr = (n1 > 0 && n2 > 0) ? dot / sqrt(n1 * n2) : 0.0;
        if (corr > best_corr) { best_corr = corr; best_off = off; }
    }

    // Exact SNR at best_off
    double sig_pow = 0, err_pow = 0, kr_rms = 0, ref_rms = 0;
    for (size_t i = 0; i < test_len * 2; i++) {
        double a = (double)kr_pcm[test_start * 2 + i];
        double b = (double)ref_pcm[(size_t)((int64_t)test_start + best_off) * 2 + i];
        double e = a - b;
        sig_pow += b * b;
        err_pow += e * e;
        kr_rms  += a * a;
        ref_rms += b * b;
    }
    best_snr = (err_pow > 0) ? 10.0 * log10(sig_pow / err_pow) : 999.0;
    printf("Kill-gate @ offset=%d frames: corr=%.6f  SNR=%.2f dB  kr_rms=%.1f  ref_rms=%.1f\n",
           best_off, best_corr, best_snr,
           sqrt(kr_rms / (test_len * 2)), sqrt(ref_rms / (test_len * 2)));

    free(mp3); free(kr_pcm); free(ref_pcm);
    return (best_snr >= 40.0) ? 0 : 2;
}
