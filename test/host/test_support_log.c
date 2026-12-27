/* Host unit test for the portable part of main/support_log.c. */
#include "support_log.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int fails;
#define CHECK(cond, what) do { \
    const bool ok_ = (cond); \
    printf("%s: %s\n", ok_ ? "ok" : "FAIL", what); \
    fails += !ok_; \
} while (0)

static SupportRing r;

static size_t read_all(char *dst, size_t cap)
{
    uint32_t pos = support_ring_start(&r);
    size_t total = 0, n;
    while (total < cap && (n = support_ring_read(&r, &pos, dst + total, cap - total < 7 ? cap - total : 7)) > 0) total += n;
    return total;
}

static bool redacts(const char *in, const char *expected)
{
    const char *const secrets[] = {"hunter22", "tok", "", "s3cretToken"};
    char buf[200];
    snprintf(buf, sizeof(buf), "%s", in);
    support_redact(buf, secrets, 4);
    if (strcmp(buf, expected) != 0) printf("  got: %s\n", buf);
    return strcmp(buf, expected) == 0;
}

int main(void)
{
    static char out[SUPPORT_LOG_SIZE + 16];

    memset(&r, 0xA5, sizeof(r));    /* PSRAM content is random after power-on */
    CHECK(!support_ring_init(&r) && read_all(out, sizeof(out)) == 0, "random memory starts empty");

    support_ring_write(&r, "before\n", 7);
    CHECK(support_ring_init(&r), "contents survive a restart");
    support_ring_write(&r, "after\n", 6);
    CHECK(read_all(out, sizeof(out)) == 13 && memcmp(out, "before\nafter\n", 13) == 0, "old and new log in order");

    r.total++;                      /* reset in the middle of an update */
    CHECK(!support_ring_init(&r) && support_ring_start(&r) == 0, "damaged header starts empty");

    char line[32];
    int len = 0;
    for (int i = 0; i < 40000; i++) {
        len = snprintf(line, sizeof(line), "line %d\n", i);
        support_ring_write(&r, line, (size_t)len);
    }
    size_t n = read_all(out, sizeof(out));
    CHECK(n == SUPPORT_LOG_SIZE, "full ring returns exactly its size");
    CHECK(memcmp(out + n - len, line, (size_t)len) == 0, "newest line is last");

    uint32_t stale = 0;
    CHECK(support_ring_read(&r, &stale, out, 1) == 1 && stale == support_ring_start(&r) + 1, "overtaken reader skips ahead");

    CHECK(redacts("pass=hunter22 again hunter22", "pass=******** again ********"), "secrets are masked everywhere");
    CHECK(redacts("token tok s3cretToken", "token tok ***********"), "short secrets do not blank normal words");
    CHECK(redacts("mqtt://ha:p@ss:w@10.0.0.2:1883 up", "mqtt://ha:******@10.0.0.2:1883 up"), "URL password is masked");
    CHECK(redacts("mqtt://10.0.0.2:1883 http://x/a@b", "mqtt://10.0.0.2:1883 http://x/a@b"), "URLs without password are unchanged");

    printf(fails ? "\n%d FAILED\n" : "\nall passed\n", fails);
    return fails != 0;
}
