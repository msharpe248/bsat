/* Linux only. Fork from a small process so wait4's peak RSS for the child
   does not include the pages of the Python process driving the experiment. */
#define _GNU_SOURCE
#include <errno.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/resource.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#ifndef OUTPUT_LIMIT
#define OUTPUT_LIMIT 65536
#endif

static void die(const char *message) {
    perror(message);
    _exit(125);
}

static double now(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) die("clock");
    return t.tv_sec + 1e-9 * t.tv_nsec;
}

static void limit(int kind, rlim_t value) {
    struct rlimit r = {value, value};
    if (setrlimit(kind, &r)) die("setrlimit");
}

int main(int argc, char **argv) {
    if (argc < 5) return 125;
    double seconds = atof(argv[1]);
    rlim_t bytes = strtoull(argv[2], NULL, 10);
    int output = atoi(argv[3]);
    if (!(seconds > 0 && seconds <= 3600) || !bytes || output < 3) return 125;

    /* Block before fork so even an immediate exit wakes sigtimedwait. */
    sigset_t set, original;
    sigemptyset(&set);
    sigaddset(&set, SIGCHLD);
    if (sigprocmask(SIG_BLOCK, &set, &original)) die("block");
    double start = now();
    pid_t pid = fork();
    if (pid < 0) die("fork");
    if (!pid) {
        if (sigprocmask(SIG_SETMASK, &original, NULL)) die("unblock");
        if (dup2(output, STDOUT_FILENO) < 0) die("dup2");
        close(output);
        limit(RLIMIT_AS, bytes);
        limit(RLIMIT_CORE, 0);
        limit(RLIMIT_FSIZE, OUTPUT_LIMIT);
        execv(argv[4], argv + 4);
        die("exec");
    }
    close(output);
    int status;
    struct rusage usage;
    for (;;) {
        pid_t res = wait4(pid, &status, WNOHANG, &usage);
        if (res == pid) break;
        if (res < 0 && errno != EINTR) die("wait4");
        double left = seconds - (now() - start);
        if (left <= 0) {
            if (kill(pid, SIGKILL) && errno != ESRCH) die("kill");
            while (wait4(pid, &status, 0, &usage) < 0)
                if (errno != EINTR) die("wait4");
            break;
        }
        time_t whole = (time_t)left;
        struct timespec timeout = {whole, (long)((left - whole) * 1e9)};
        if (sigtimedwait(&set, NULL, &timeout) < 0 && errno != EAGAIN && errno != EINTR)
            die("sigtimedwait");
    }
    double wall = now() - start;
    double cpu = usage.ru_utime.tv_sec + usage.ru_stime.tv_sec +
                 1e-6 * (usage.ru_utime.tv_usec + usage.ru_stime.tv_usec);
    int code = WIFEXITED(status) ? WEXITSTATUS(status) : -WTERMSIG(status);
    printf("%.9f %.6f %ld %d\n", wall, cpu, usage.ru_maxrss, code);
    return 0;
}
