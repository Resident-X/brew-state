/* Two-dimensional finite-difference capacitance of printed traces, per millimetre of length.
 *
 *   cap2d micro  ER W T H GAP   trace(s) of width W and thickness T on a dielectric of height H over a plane
 *   cap2d strip  ER W T D1 D2   one trace between two planes, D1 below and D2 above it, all dielectric
 *
 * Lengths in millimetres, capacitance printed in pF per millimetre as `name value` lines:
 *   c_single            one trace alone
 *   c_self, c_mutual    micro with GAP > 0: the second trace of the pair grounded, and the mutual capacitance
 * The model is Laplace's equation on a graded tensor grid with Dirichlet boundaries far from the conductors
 * (a plane at the bottom of the micro box and at the bottom and top of the strip box). Solder mask and the
 * board's outer air-to-resin step are not modelled beyond the air above the trace. Capacitance comes from the
 * stored energy of the converged solution, which is variational, so it is accurate to the grid's second order.
 * Needs only a C compiler: cc -O2 -o cap2d cap2d.c -lm
 */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define EPS0_PF_PER_MM 8.8541878128e-3
#define D0 0.005
#define GROW 1.15
#define DMAX 0.25
#define MARGIN 3.0

typedef struct { double *v; int n; } Axis;

static int cmp(const void *a, const void *b) { double x = *(const double *)a, y = *(const double *)b; return (x > y) - (x < y); }

/* Grade the interval [a,b] from both ends and append the interior nodes and b. */
static void grade(double a, double b, double *out, int *n) {
    double len = b - a;
    int cap = 4096, k = 0;
    double *steps = malloc(sizeof(double) * cap);
    double acc = 0, s = D0;
    while (acc + s < len / 2) { steps[k++] = s; acc += s; s = fmin(s * GROW, DMAX); }
    int half = k;
    double total = 2 * acc;
    int count = 2 * half;
    if (count == 0) { steps[0] = len; count = 1; total = len; }
    else { for (int i = 0; i < half; i++) steps[half + i] = steps[half - 1 - i]; }
    /* a middle step closes the gap between the two graded halves */
    double rest = len - total;
    if (rest > 1e-12) { /* insert the closing step in the middle */
        for (int i = count; i > half; i--) steps[i] = steps[i - 1];
        steps[half] = rest; count++;
    }
    double x = a;
    for (int i = 0; i < count; i++) { x += steps[i]; out[(*n)++] = x; }
    out[*n - 1] = b;
    free(steps);
}

static Axis build_axis(double *bp, int nbp) {
    qsort(bp, nbp, sizeof(double), cmp);
    double *pts = malloc(sizeof(double) * 20000);
    int n = 0;
    pts[n++] = bp[0];
    for (int i = 0; i + 1 < nbp; i++) if (bp[i + 1] - bp[i] > 1e-12) grade(bp[i], bp[i + 1], pts, &n);
    Axis ax = { pts, n };
    return ax;
}

typedef struct { double x0, x1, y0, y1, volt; } Rect;

static int in_rect(const Rect *r, double x, double y) {
    const double e = 1e-9;
    return x >= r->x0 - e && x <= r->x1 + e && y >= r->y0 - e && y <= r->y1 + e;
}

/* Solve with the given conductor potentials; return the stored energy in units of EPS0 per unit depth. */
static double solve(const Axis *X, const Axis *Y, double **eps, const Rect *conds, int nc, const double *volts) {
    int nx = X->n, ny = Y->n;
    double *phi = calloc((size_t)nx * ny, sizeof(double));
    char *fixed = calloc((size_t)nx * ny, 1);
    for (int i = 0; i < nx; i++) for (int j = 0; j < ny; j++) {
        if (i == 0 || j == 0 || i == nx - 1 || j == ny - 1) { fixed[i * ny + j] = 1; }
        for (int c = 0; c < nc; c++) if (in_rect(&conds[c], X->v[i], Y->v[j])) { fixed[i * ny + j] = 1; phi[i * ny + j] = volts[c]; }
    }
    /* the strip box has its top boundary grounded and the micro box too, so every outer node is fixed at 0 */
    double *gE = malloc(sizeof(double) * (size_t)nx * ny), *gN = malloc(sizeof(double) * (size_t)nx * ny);
    for (int i = 0; i < nx; i++) for (int j = 0; j < ny; j++) {
        gE[i * ny + j] = gN[i * ny + j] = 0;
        if (i + 1 < nx) {
            double hx = X->v[i + 1] - X->v[i], dl = (j > 0) ? Y->v[j] - Y->v[j - 1] : 0, du = (j + 1 < ny) ? Y->v[j + 1] - Y->v[j] : 0;
            double el = (j > 0) ? eps[i][j - 1] : 0, eu = (j + 1 < ny) ? eps[i][j] : 0;
            gE[i * ny + j] = (el * dl + eu * du) / (2 * hx);
        }
        if (j + 1 < ny) {
            double hy = Y->v[j + 1] - Y->v[j], dl = (i > 0) ? X->v[i] - X->v[i - 1] : 0, dr = (i + 1 < nx) ? X->v[i + 1] - X->v[i] : 0;
            double el = (i > 0) ? eps[i - 1][j] : 0, er = (i + 1 < nx) ? eps[i][j] : 0;
            gN[i * ny + j] = (el * dl + er * dr) / (2 * hy);
        }
    }
    const double omega = 1.9;
    for (int it = 0; it < 40000; it++) {
        double worst = 0;
        for (int i = 1; i < nx - 1; i++) for (int j = 1; j < ny - 1; j++) {
            int k = i * ny + j;
            if (fixed[k]) continue;
            double ge = gE[k], gw = gE[k - ny], gn = gN[k], gs = gN[k - 1];
            double nv = (ge * phi[k + ny] + gw * phi[k - ny] + gn * phi[k + 1] + gs * phi[k - 1]) / (ge + gw + gn + gs);
            double d = omega * (nv - phi[k]);
            phi[k] += d;
            if (fabs(d) > worst) worst = fabs(d);
        }
        if (worst < 1e-11) break;
    }
    double w = 0;
    for (int i = 0; i < nx; i++) for (int j = 0; j < ny; j++) {
        int k = i * ny + j;
        if (i + 1 < nx) { double d = phi[k + ny] - phi[k]; w += 0.5 * gE[k] * d * d; }
        if (j + 1 < ny) { double d = phi[k + 1] - phi[k]; w += 0.5 * gN[k] * d * d; }
    }
    free(phi); free(fixed); free(gE); free(gN);
    return w;
}

int main(int argc, char **argv) {
    if (argc != 7) { fprintf(stderr, "usage: cap2d micro|strip ER W T H|D1 GAP|D2\n"); return 2; }
    int strip = strcmp(argv[1], "strip") == 0;
    double er = atof(argv[2]), w = atof(argv[3]), t = atof(argv[4]), a = atof(argv[5]), b = atof(argv[6]);
    double gap = strip ? 0 : b;
    double ytop = strip ? a + t + b : a + t + MARGIN;
    double xc = 0, bx[16], by[16];
    int nbx = 0, nby = 0;
    Rect cond[2];
    int nc = 1;
    double y0 = strip ? a : a;
    cond[0] = (Rect){ xc - w / 2, xc + w / 2, y0, y0 + t, 1.0 };
    if (gap > 0) { double x2 = xc + w + gap; cond[1] = (Rect){ x2 - w / 2, x2 + w / 2, y0, y0 + t, 0.0 }; nc = 2; }
    double xl = cond[0].x0 - MARGIN, xr = cond[nc - 1].x1 + MARGIN;
    bx[nbx++] = xl; bx[nbx++] = xr;
    for (int c = 0; c < nc; c++) { bx[nbx++] = cond[c].x0; bx[nbx++] = cond[c].x1; }
    by[nby++] = 0; by[nby++] = ytop; by[nby++] = y0; by[nby++] = y0 + t;
    if (!strip) by[nby++] = a;
    Axis X = build_axis(bx, nbx), Y = build_axis(by, nby);
    double result[2][3];
    for (int air = 0; air < 2; air++) {
        double **eps = malloc(sizeof(double *) * X.n);
        for (int i = 0; i < X.n; i++) {
            eps[i] = malloc(sizeof(double) * Y.n);
            for (int j = 0; j + 1 < Y.n; j++) {
                double ym = 0.5 * (Y.v[j] + Y.v[j + 1]);
                double e = 1.0;
                if (!air) { if (strip) e = er; else if (ym < a) e = er; }
                eps[i][j] = e;
            }
            eps[i][Y.n - 1] = 1.0;
        }
        double v1[2] = { 1.0, 0.0 }, v2[2] = { 1.0, 1.0 };
        double wa = solve(&X, &Y, eps, cond, nc, v1);
        result[air][0] = 2 * wa * EPS0_PF_PER_MM;
        if (nc == 2) {
            double we = solve(&X, &Y, eps, cond, nc, v2);
            result[air][1] = 2 * wa * EPS0_PF_PER_MM;               /* c_self: the other trace grounded */
            result[air][2] = (2 * wa - we) * EPS0_PF_PER_MM;        /* c_mutual = C11 - W_even */
        }
        for (int i = 0; i < X.n; i++) free(eps[i]);
        free(eps);
    }
    if (nc == 1) {
        printf("c_single %.8g\nc_single_air %.8g\n", result[0][0], result[1][0]);
    } else {
        printf("c_single %.8g\nc_single_air %.8g\nc_self %.8g\nc_mutual %.8g\nc_mutual_air %.8g\n", result[0][0], result[1][0], result[0][1], result[0][2], result[1][2]);
    }
    return 0;
}
