/* Host unit test for main/harmonic_detector.c — run from the repo root: gcc -std=c11 -Wall -Wextra -Werror -Imain test/host/test_harmonic_detector.c main/harmonic_detector.c main/spectrum_net.c -lm -o /tmp/test_hd && /tmp/test_hd */
#include <math.h>
#include <stdio.h>
#include <string.h>
#include <stdint.h>
#include <stdlib.h>
#include "harmonic_detector.h"
static int fails;
#define CHECK(c, m) do { if (!(c)) { printf("FAIL: %s\n", m); fails++; } else printf("ok: %s\n", m); } while (0)
static float psd[HD_PSD_BINS];

/* Own generator: rand() differs between platforms. */
#ifndef SEED
#define SEED 1u
#endif
static uint32_t rng = SEED;
static float uniform(void) {    /* (0, 1) */
    rng = rng * 1664525u + 1013904223u;
    return ((float)(rng >> 9) + 0.5f) / 8388608.f;
}

/* Noise power per bin is exponentially distributed; tilt adds wind rumble. */
static void noise(float rumble) {
    for (int k = 0; k < HD_PSD_BINS; k++) {
        psd[k] = -logf(uniform()) * (1.f + rumble / (1.f + (float)(k * k) / 100.f));
    }
}
static void tone(float hz, float power) {
    int k = (int)lroundf(hz / HD_BIN_HZ);
    psd[k] += power; psd[k - 1] += power / 4; psd[k + 1] += power / 4;
}
/* Feed 80 frames (~10 s); returns number of ALARM transitions. */
static int feed(HarmonicDetector *d, float f0, int n_harm, float power, float rumble, float step) {
    int alarms = 0;
    for (int i = 0; i < 80; i++) {
        /* step > 0: pitch jumps every frame, like speech or animal calls */
        float f = f0 * (1.f + step * (float)(i * 7 % 5));
        noise(rumble);
        for (int h = 1; h <= n_harm; h++) tone(f * (float)h, power);
        alarms += harmonic_detector_process(d, psd) == HD_ALARM;
    }
    return alarms;
}
/* DJI Mini 4 Pro at 30-50 m: 60 spectra from batear-datasets clip
 * 20260428_080520 (from 4 s), 0.5 dB per step. */
static int feed_recording(HarmonicDetector *d, const char *path) {
    static unsigned char rec[60][HD_PSD_BINS];
    FILE *f = fopen(path, "rb");
    if (!f || fread(rec, sizeof rec, 1, f) != 1) { printf("cannot read %s\n", path); exit(1); }
    fclose(f);
    int alarms = 0;
    for (int i = 0; i < 60; i++) {
        for (int k = 0; k < HD_PSD_BINS; k++) psd[k] = powf(10.f, ((float)rec[i][k] - 255.f) / 20.f);
        alarms += harmonic_detector_process(d, psd) == HD_ALARM;
    }
    return alarms;
}
static int hum(HarmonicDetector *d, float power, int frames) {
    static const float lines[] = {207, 277, 348, 406, 453, 492, 527, 566, 633, 766, 812, 859, 898, 1031};
    int alarms = 0;
    for (int i = 0; i < frames; i++) {
        noise(0);
        for (unsigned h = 0; h < sizeof lines / sizeof lines[0]; h++) tone(lines[h], power);
        alarms += harmonic_detector_process(d, psd) == HD_ALARM;
    }
    return alarms;
}
/* A detector that has heard only noise for 15 s. */
static HarmonicDetector ready(void) {
    HarmonicDetector d = {0};
    for (int i = 0; i < 120; i++) { noise(0); harmonic_detector_process(&d, psd); }
    return d;
}
int main(void) {
    HarmonicDetector d = ready();
    CHECK(feed(&d, 0, 0, 0, 0, 0) == 0, "white noise does not alarm");
    CHECK(feed(&d, 0, 0, 0, 1e5f, 0) == 0, "wind rumble does not alarm");

    /* Known weak spot: some steady pure tones do alarm. Keep it from growing. */
    int tones = 0, hits = 0;
    for (float hz = 130.f; hz < 6000.f; hz *= 1.1f, tones++) {
        d = ready();
        hits += feed(&d, hz, 1, 1e4f, 0, 0) > 0;
    }
    printf("steady tones that alarm: %d of %d\n", hits, tones);
    CHECK(hits * 4 <= tones, "at most a quarter of strong steady tones alarm");

    d = ready();
    CHECK(feed(&d, 220, 8, 200, 0, 0.12f) == 0, "jumping pitch does not alarm");

    d = ready();
    CHECK(feed_recording(&d, "test/host/data/mini4pro_psd.bin") == 1 && d.alarm, "recorded drone alarms once and holds");
    CHECK(d.f0_hz >= 150.f && d.f0_hz <= 900.f, "f0 is reported");
    CHECK(harmonic_detector_confidence(&d) > 0.5f && harmonic_detector_confidence(&d) <= 1.f, "confidence in range");
    CHECK(feed(&d, 0, 0, 0, 0, 0) == 0 && !d.alarm, "alarm clears in background noise");

    /* Machine hum, like the lines a Heltec V3 with an ICS-43434 picked up in a room without drones. */
    int raised = 0;
    for (float p = 6; p < 2000; p *= 3) {
        d = (HarmonicDetector){0};
        const int n = hum(&d, p, 1200);
        printf("hum at power %.0f: %d alarms, score %.2f\n", (double)p, n, (double)d.score);
        raised += n;
    }
    CHECK(raised == 0, "machine hum never alarms");
    CHECK(feed_recording(&d, "test/host/data/mini4pro_psd.bin") == 1, "drone still alarms after minutes of hum");

    d = (HarmonicDetector){0};
    CHECK(feed_recording(&d, "test/host/data/mini4pro_psd.bin") == 1, "drone present at power-on alarms");

    d = ready();
    int alarms = 0;
    memset(psd, 0, sizeof psd);     /* a stopped microphone delivers zeros */
    for (int i = 0; i < 80; i++) alarms += harmonic_detector_process(&d, psd) == HD_ALARM;
    CHECK(alarms == 0 && d.f0_hz == 0.f, "silence does not alarm");

    printf(fails ? "\n%d FAILED\n" : "\nall passed\n", fails);
    return fails != 0;
}
