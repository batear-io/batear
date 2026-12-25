/* Host unit test for main/harmonic_detector.c — run: gcc -std=c11 -Wall -Wextra -Werror -Imain test/host/test_harmonic_detector.c main/harmonic_detector.c -lm -o /tmp/test_hd && /tmp/test_hd */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include "harmonic_detector.h"
static int fails;
#define CHECK(c, m) do { if (!(c)) { printf("FAIL: %s\n", m); fails++; } else printf("ok: %s\n", m); } while (0)
static float psd[HD_PSD_BINS];

/* Noise power per bin is exponentially distributed; tilt adds wind rumble. */
static void noise(float rumble) {
    for (int k = 0; k < HD_PSD_BINS; k++) {
        float u = ((float)rand() + 1.f) / ((float)RAND_MAX + 2.f);
        psd[k] = -logf(u) * (1.f + rumble / (1.f + (float)(k * k) / 100.f));
    }
}
static void tone(float hz, float power) {
    int k = (int)lroundf(hz / HD_BIN_HZ);
    psd[k] += power; psd[k - 1] += power / 4; psd[k + 1] += power / 4;
}
/* Feed 80 frames (~10 s); returns number of ALARM transitions. */
static int feed(HarmonicDetector *d, float f0, int n_harm, float power, float rumble, HarmonicScore *last) {
    int alarms = 0;
    for (int i = 0; i < 80; i++) {
        noise(rumble);
        for (int h = 1; h <= n_harm; h++) tone(f0 * (float)h, power);
        *last = harmonic_score(psd);
        alarms += harmonic_detector_update(d, last->score) == HD_ALARM;
    }
    return alarms;
}
int main(void) {
    HarmonicScore s;
    srand(1);

    HarmonicDetector d = {0};
    CHECK(feed(&d, 0, 0, 0, 0, &s) == 0, "white noise does not alarm");
    CHECK(feed(&d, 0, 0, 0, 1e5f, &s) == 0, "wind rumble does not alarm");
    CHECK(feed(&d, 440, 1, 1e4f, 0, &s) == 0, "single strong tone does not alarm");

    d = (HarmonicDetector){0};
    CHECK(feed(&d, 220, 8, 50, 0, &s) == 1 && d.alarm, "harmonic comb alarms once and holds");
    CHECK(fabsf(s.f0_hz - 220.f) <= HD_BIN_HZ, "f0 is found");
    CHECK(harmonic_detector_confidence(&d) > 0.4f && harmonic_detector_confidence(&d) <= 1.f, "confidence in range");
    CHECK(feed(&d, 0, 0, 0, 0, &s) == 0 && !d.alarm, "alarm clears in background noise");

    d = (HarmonicDetector){0};
    CHECK(feed(&d, 220, 8, 50, 1e3f, &s) == 1, "comb alarms under wind rumble");

    for (int k = 0; k < HD_PSD_BINS; k++) psd[k] = 0.f;
    CHECK(harmonic_score(psd).score == 0.f, "all-zero spectrum scores 0");

    printf(fails ? "\n%d FAILED\n" : "\nall passed\n", fails);
    return fails != 0;
}
