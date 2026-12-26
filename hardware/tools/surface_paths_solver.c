/* The shortest way along the surfaces of a populated board from one conductor to every other, for surface_paths.py.
 *
 * usage: surface_paths_solver SCENE   (then commands on standard input, answers on standard output)
 *
 * The board is a slab with holes through it, its top at height 0 and its back at minus its thickness. A part is a set
 * of boxes, each either insulation or the metal of one conductor. Every surface is a sheet of points one grid step
 * apart: the front, the back, the wall of each edge and slot unrolled, and the six faces of each insulating box. A way
 * runs along a sheet in straight steps, and from one surface to another, or across a corner of a slot, through the air
 * in one straight step shorter than the bridging gap that no solid stands in. Its length is the sum of its steps. It
 * starts on the conductor asked about and ends where it first meets another one; no way passes through a conductor.
 *
 * The scene file gives the grid, the outline and its cut-outs, the conductors (1 for a mains one, 0 for any other, and
 * its net), the copper of the front (0) and the back (1), and the plan of every lead the parts may have. The commands:
 *   S n, then n boxes "metal conductor part x0 y0 z0 x1 y1 z1"   the parts as they stand from here on
 *   R conductor kind limit gap bridged target   kind 0: the ways to conductors that are not mains; 1: to mains of another net;
 *                                       to every one shorter than the limit where the target is -1, or to that one alone
 *       A gap in air is crossed up to `gap`, and one of `bridged` or more is charged a toll for each mm over that, so that
 *       a search over the parts' places is drawn to close it; where the two are the same no toll is ever charged.
 * R answers one line for each conductor reached, "E conductor length count" and count points "x y z owner", where owner
 * is the part whose face the point lies on, -1 the board and -2 the wall of an edge or slot, and then a line ".".
 */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define TOLL 4.0     /* the charge for each mm a step through the air is over the bridging gap */
#define CELL 2.0     /* the side of the squares that find the boxes near a point, mm */
#define SKIN 0.012   /* how deep in a solid a straight step must go to be through it, mm */
#define TOUCH 1e-3   /* two surfaces nearer than this touch, mm */
#define LITTLE 2e-3  /* a way shorter by less than this is not taken up, mm */
#define TIE 1e-5     /* the cost of leaving a surface, so of two equal ways the one on the board is given, mm */

typedef struct { double lo[3], hi[3]; int metal, item, part, base[6], nu[6], nv[6]; } Box;
typedef struct { int base, count; double *x, *y; } Wall;
typedef struct { float key, dist; int node; } Entry;

static double step, X0, Y0, thick, gap, bridged, limit;
static int W, H, levels, wall_total, box_base, total, room;
static unsigned char *solid, *near_edge;
static int *copper[2], *cond, *prev, *stamp, turn = 0;
static float *dist, *ahead, *ahead_any, *ahead_one;
static int items, *domain, *net;
static Wall *walls; static int nwalls;
static int *wall_head, *wall_next, *wall_of, BW, BH;
static Box *boxes; static int nboxes;
static int **near_list, *near_count, CW, CH;
static int source, kind, wanted, ahead_of = -1;
static int nleads, *lead_item; static double (*lead_plan)[4];
static float *best_len; static int *best_from; static double (*best_end)[3];
static Entry *heap; static int heap_n, heap_room;
static int (*steps)[2], nsteps, nshort;
static int *painted, *painted_was, npainted, painted_room;

static void die(const char *what) { fprintf(stderr, "%s\n", what); exit(2); }
static void *need(void *p) { if (!p) die("out of memory"); return p; }
static double num(FILE *f) { double v; if (fscanf(f, "%lf", &v) != 1) die("the scene or a command ends early"); return v; }
static int whole(FILE *f) { int v; if (fscanf(f, "%d", &v) != 1) die("the scene or a command ends early"); return v; }
static int imin(int a, int b) { return a < b ? a : b; }
static int imax(int a, int b) { return a > b ? a : b; }

static void push(float key, float d, int node) {
    if (heap_n == heap_room) heap = need(realloc(heap, sizeof(Entry) * (heap_room = heap_room * 2 + 1024)));
    int i = heap_n++;
    while (i && heap[(i - 1) / 2].key > key) { heap[i] = heap[(i - 1) / 2]; i = (i - 1) / 2; }
    heap[i].key = key; heap[i].dist = d; heap[i].node = node;
}

static Entry pop(void) {
    Entry top = heap[0], last = heap[--heap_n];
    int i = 0;
    for (;;) {
        int c = 2 * i + 1;
        if (c >= heap_n) break;
        if (c + 1 < heap_n && heap[c + 1].key < heap[c].key) c++;
        if (heap[c].key >= last.key) break;
        heap[i] = heap[c]; i = c;
    }
    heap[i] = last;
    return top;
}

/* --- Drawing the outline and the copper on the grid --- */

/* Calls put(cell) for each grid point inside the corners by the even-odd rule, or no more than half a step off their line. */
static void draw(int n, const double *x, const double *y, void (*put)(int)) {
    double reach = 0.49 * step, cross[4096];
    double low = 1e18, high = -1e18;
    for (int i = 0; i < n; i++) { if (y[i] < low) low = y[i]; if (y[i] > high) high = y[i]; }
    for (int r = imax(0, (int)ceil((low - Y0) / step)); r <= imin(H - 1, (int)floor((high - Y0) / step)); r++) {
        double py = Y0 + r * step; int k = 0;
        for (int i = 0, j = n - 1; i < n; j = i++)
            if ((y[i] > py) != (y[j] > py)) { if (k == 4096) die("a polygon crosses one line of the grid too often");
                cross[k++] = x[i] + (py - y[i]) * (x[j] - x[i]) / (y[j] - y[i]); }
        for (int a = 1; a < k; a++) { double v = cross[a]; int b = a; while (b && cross[b - 1] > v) { cross[b] = cross[b - 1]; b--; } cross[b] = v; }
        for (int a = 0; a + 1 < k; a += 2)
            for (int c = imax(0, (int)ceil((cross[a] - X0) / step)); c <= imin(W - 1, (int)floor((cross[a + 1] - X0) / step)); c++) put(r * W + c);
    }
    for (int i = 0, j = n - 1; i < n; j = i++) {
        double ax = x[j], ay = y[j], dx = x[i] - ax, dy = y[i] - ay, l2 = dx * dx + dy * dy;
        for (int r = imax(0, (int)ceil((fmin(ay, y[i]) - reach - Y0) / step)); r <= imin(H - 1, (int)floor((fmax(ay, y[i]) + reach - Y0) / step)); r++) {
            double py = Y0 + r * step, t0 = 0, t1 = 1;
            if (fabs(dy) > 1e-9) { t0 = (py - reach - ay) / dy; t1 = (py + reach - ay) / dy; if (t0 > t1) { double s = t0; t0 = t1; t1 = s; } t0 = fmax(0, fmin(1, t0)); t1 = fmax(0, fmin(1, t1)); }
            double xa = ax + t0 * dx, xb = ax + t1 * dx; if (xa > xb) { double s = xa; xa = xb; xb = s; }
            for (int c = imax(0, (int)ceil((xa - reach - X0) / step)); c <= imin(W - 1, (int)floor((xb + reach - X0) / step)); c++) {
                double px = X0 + c * step, t = l2 > 0 ? ((px - ax) * dx + (py - ay) * dy) / l2 : 0; t = fmax(0, fmin(1, t));
                if (hypot(px - ax - t * dx, py - ay - t * dy) <= reach) put(r * W + c);
            }
        }
    }
}

static unsigned char *mask;
static void put_mask(int c) { mask[c] = 1; }
static int paint_layer, paint_item;
static void put_copper(int c) { if (solid[c]) copper[paint_layer][c] = paint_item; }

/* The distance from each grid point to the nearest one marked, exact, by the parabola method, one axis at a time. */
static void spread(double *f, int n, double *out, int *v, double *z) {
    int k = 0; v[0] = 0; z[0] = -1e18; z[1] = 1e18;
    for (int q = 1; q < n; q++) {
        double s;
        for (;;) { s = ((f[q] + (double)q * q) - (f[v[k]] + (double)v[k] * v[k])) / (2.0 * q - 2.0 * v[k]); if (s > z[k] || k == 0) break; k--; }
        if (s <= z[k]) s = z[k];
        k++; v[k] = q; z[k] = s; z[k + 1] = 1e18;
    }
    for (int q = 0, i = 0; q < n; q++) { while (z[i + 1] < q) i++; out[q] = (double)(q - v[i]) * (q - v[i]) + f[v[i]]; }
}

static void measure_ahead(int item) {
    memset(mask, 0, W * H);
    for (int l = 0; l < 2; l++) for (int c = 0; c < W * H; c++) { int m = copper[l][c]; if (m >= 0 && (item < 0 ? !domain[m] : m == item)) mask[c] = 1; }
    for (int i = 0; i < nleads; i++) if (item < 0 ? !domain[lead_item[i]] : lead_item[i] == item)
        for (int r = imax(0, (int)floor((lead_plan[i][1] - Y0) / step)); r <= imin(H - 1, (int)ceil((lead_plan[i][3] - Y0) / step)); r++)
            for (int c = imax(0, (int)floor((lead_plan[i][0] - X0) / step)); c <= imin(W - 1, (int)ceil((lead_plan[i][2] - X0) / step)); c++) mask[r * W + c] = 1;
    int n = imax(W, H);
    double *f = need(malloc(sizeof(double) * n)), *o = need(malloc(sizeof(double) * n)), *z = need(malloc(sizeof(double) * (n + 1)));
    double *g = need(malloc(sizeof(double) * W * H)); int *v = need(malloc(sizeof(int) * n));
    for (int x = 0; x < W; x++) { for (int y = 0; y < H; y++) f[y] = mask[y * W + x] ? 0 : 1e9; spread(f, H, o, v, z); for (int y = 0; y < H; y++) g[y * W + x] = o[y]; }
    for (int y = 0; y < H; y++) { spread(g + y * W, W, o, v, z); for (int x = 0; x < W; x++) ahead[y * W + x] = (float)fmax(0, sqrt(o[x]) * step - 1.5 * step); }
    free(f); free(o); free(z); free(g); free(v);
}

static void read_scene(const char *path) {
    FILE *f = fopen(path, "r"); if (!f) die("the scene file cannot be opened");
    step = num(f); X0 = num(f); Y0 = num(f); W = whole(f); H = whole(f); thick = num(f);
    int cells = W * H; levels = imax(1, (int)lround(thick / step));
    solid = need(calloc(cells, 1)); near_edge = need(calloc(cells, 1)); mask = need(calloc(cells, 1)); ahead_any = need(malloc(sizeof(float) * cells)); ahead_one = need(malloc(sizeof(float) * cells));
    int loops = whole(f); walls = need(calloc(imax(1, loops), sizeof(Wall))); nwalls = loops; wall_total = 0;
    for (int l = 0; l < loops; l++) {
        int hole = whole(f), n = whole(f); double *x = need(malloc(sizeof(double) * n)), *y = need(malloc(sizeof(double) * n)), length = 0;
        for (int i = 0; i < n; i++) { x[i] = num(f); y[i] = num(f); }
        memset(mask, 0, cells); draw(n, x, y, put_mask);
        if (!hole) { for (int c = 0; c < cells; c++) solid[c] |= mask[c]; }
        else { /* a point on the line of a cut-out is the board's edge, so only the points off the line are taken out */
            unsigned char *inside = need(malloc(cells)); memcpy(inside, mask, cells);
            for (int i = 0, j = n - 1; i < n; j = i++) { int m = imax(1, (int)ceil(hypot(x[i] - x[j], y[i] - y[j]) / (step / 4)));
                for (int k = 0; k <= m; k++) { double px = x[j] + (x[i] - x[j]) * k / m, py = y[j] + (y[i] - y[j]) * k / m;
                    int c = (int)lround((px - X0) / step), r = (int)lround((py - Y0) / step);
                    if (c >= 0 && r >= 0 && c < W && r < H && hypot(X0 + c * step - px, Y0 + r * step - py) <= 0.49 * step) inside[r * W + c] = 0; } }
            for (int c = 0; c < cells; c++) if (inside[c]) solid[c] = 0;
            free(inside);
        }
        for (int i = 0, j = n - 1; i < n; j = i++) length += hypot(x[i] - x[j], y[i] - y[j]);
        Wall *w = &walls[l]; w->count = imax(3, (int)ceil(length / step)); w->base = wall_total; wall_total += w->count * (levels + 1);
        w->x = need(malloc(sizeof(double) * w->count)); w->y = need(malloc(sizeof(double) * w->count));
        double done = 0; int k = 0;
        for (int i = 0; i < n; i++) { int j = (i + 1) % n; double s = hypot(x[j] - x[i], y[j] - y[i]);
            while (k < w->count && k * length / w->count <= done + s + 1e-9) { double t = s > 0 ? (k * length / w->count - done) / s : 0; w->x[k] = x[i] + t * (x[j] - x[i]); w->y[k] = y[i] + t * (y[j] - y[i]); k++; }
            done += s; }
        while (k < w->count) { w->x[k] = x[0]; w->y[k] = y[0]; k++; }
        free(x); free(y);
    }
    for (int r = 0; r < H; r++) for (int c = 0; c < W; c++) if (!solid[r * W + c])
        for (int a = imax(0, r - 3); a <= imin(H - 1, r + 3); a++) for (int b = imax(0, c - 3); b <= imin(W - 1, c + 3); b++) near_edge[a * W + b] = 1;
    BW = (int)(W * step) + 2; BH = (int)(H * step) + 2;
    wall_head = need(malloc(sizeof(int) * BW * BH)); for (int i = 0; i < BW * BH; i++) wall_head[i] = -1;
    int columns = wall_total / (levels + 1); wall_next = need(malloc(sizeof(int) * (columns + 1))); wall_of = need(malloc(sizeof(int) * (columns + 1)));
    for (int l = 0, n = 0; l < nwalls; l++) for (int k = 0; k < walls[l].count; k++, n++) {
        int bx = imax(0, imin(BW - 1, (int)(walls[l].x[k] - X0))), by = imax(0, imin(BH - 1, (int)(walls[l].y[k] - Y0)));
        wall_of[n] = l; wall_next[n] = wall_head[by * BW + bx]; wall_head[by * BW + bx] = n; }
    items = whole(f); domain = need(malloc(sizeof(int) * imax(1, items))); net = need(malloc(sizeof(int) * imax(1, items)));
    for (int i = 0; i < items; i++) { domain[i] = whole(f); net[i] = whole(f); }
    for (int l = 0; l < 2; l++) { copper[l] = need(malloc(sizeof(int) * cells)); for (int c = 0; c < cells; c++) copper[l][c] = -1; }
    int polygons = whole(f);
    while (polygons--) { paint_layer = whole(f); paint_item = whole(f); int n = whole(f); double *x = need(malloc(sizeof(double) * n)), *y = need(malloc(sizeof(double) * n));
        for (int i = 0; i < n; i++) { x[i] = num(f); y[i] = num(f); }
        draw(n, x, y, put_copper); free(x); free(y); }
    nleads = whole(f); lead_item = need(malloc(sizeof(int) * imax(1, nleads))); lead_plan = need(malloc(sizeof(double) * 4 * imax(1, nleads)));
    for (int i = 0; i < nleads; i++) { lead_item[i] = whole(f); for (int k = 0; k < 4; k++) lead_plan[i][k] = num(f); }
    ahead = ahead_any; measure_ahead(-1); fclose(f);
    best_len = need(malloc(sizeof(float) * imax(1, items))); best_from = need(malloc(sizeof(int) * imax(1, items))); best_end = need(malloc(sizeof(double) * 3 * imax(1, items)));
    box_base = 2 * cells + wall_total; CW = (int)(W * step / CELL) + 2; CH = (int)(H * step / CELL) + 2;
    near_list = need(calloc(CW * CH, sizeof(int *))); near_count = need(calloc(CW * CH, sizeof(int)));
    int n = 0; steps = need(malloc(sizeof(int) * 2 * 41 * 41));
    for (int pass = 0; pass < 2; pass++) { for (int a = -20; a <= 20; a++) for (int b = -20; b <= 20; b++) {
        int p = abs(a), q = abs(b); while (q) { int t = p % q; p = q; q = t; }
        int is_short = abs(a) <= 5 && abs(b) <= 5; if (p == 1 && is_short == !pass) { steps[n][0] = a; steps[n][1] = b; n++; } }
        if (!pass) nshort = n; }
    nsteps = n;
}

/* --- Points --- */

static void spot(int node, double *p, int *owner, int *box, int *face, int *iu, int *iv) {
    int cells = W * H; *box = -1;
    if (node < 2 * cells) { int c = node % cells; p[0] = X0 + (c % W) * step; p[1] = Y0 + (c / W) * step; p[2] = node < cells ? 0 : -thick; *owner = -1; return; }
    if (node < box_base) { int k = node - 2 * cells, column = k / (levels + 1), l = wall_of[column]; Wall *w = &walls[l]; int s = column - w->base / (levels + 1);
        p[0] = w->x[s]; p[1] = w->y[s]; p[2] = -thick * (k % (levels + 1)) / levels; *owner = -2; return; }
    int lo = 0, hi = nboxes - 1; /* the last insulating box whose points begin at or before this one */
    while (lo < hi) { int m = (lo + hi + 1) / 2; if (boxes[m].base[0] <= node) lo = m; else hi = m - 1; }
    while (boxes[lo].metal) lo--;
    Box *b = &boxes[lo]; int f = 5; while (b->base[f] > node) f--;
    int k = node - b->base[f], a = f / 2, u = (a + 1) % 3, v = (a + 2) % 3;
    *iu = k % (b->nu[f] + 1); *iv = k / (b->nu[f] + 1);
    p[a] = f % 2 ? b->hi[a] : b->lo[a]; p[u] = b->lo[u] + (b->hi[u] - b->lo[u]) * *iu / b->nu[f]; p[v] = b->lo[v] + (b->hi[v] - b->lo[v]) * *iv / b->nv[f];
    *owner = b->part; *box = lo; *face = f;
}

static int square(double x, double y) { return imax(0, imin(CH - 1, (int)((y - Y0) / CELL))) * CW + imax(0, imin(CW - 1, (int)((x - X0) / CELL))); }

static int is_solid(double x, double y) { int c = (int)lround((x - X0) / step), r = (int)lround((y - Y0) / step); return c >= 0 && r >= 0 && c < W && r < H && solid[r * W + c]; }

/* Whether nothing solid stands in the straight line from p to q, shorter than the gap; `end` is a conductor not counted. */
static int clear(const double *p, const double *q, int end) {
    int s = square(p[0], p[1]);
    for (int k = 0; k < near_count[s]; k++) {
        Box *b = &boxes[near_list[s][k]]; double t0 = 0, t1 = 1; int out = 0;
        if (b->metal && (b->item == source || b->item == end)) continue;
        for (int a = 0; a < 3 && !out; a++) {
            double lo = b->lo[a] + SKIN, hi = b->hi[a] - SKIN, d = q[a] - p[a];
            if (fabs(d) < 1e-12) { if (p[a] <= lo || p[a] >= hi) out = 1; continue; }
            double u = (lo - p[a]) / d, v = (hi - p[a]) / d; if (u > v) { double w = u; u = v; v = w; }
            if (u > t0) t0 = u; if (v < t1) t1 = v; if (t0 >= t1) out = 1;
        }
        if (!out) return 0;
    }
    if ((p[2] > -TOUCH && q[2] > -TOUCH) || (p[2] < TOUCH - thick && q[2] < TOUCH - thick)) return 1;
    double l = sqrt((p[0] - q[0]) * (p[0] - q[0]) + (p[1] - q[1]) * (p[1] - q[1]) + (p[2] - q[2]) * (p[2] - q[2])); int n = (int)(l / (step / 2)) + 1;
    for (int k = 1; k < n; k++) { double t = (double)k / n, x = p[0] + t * (q[0] - p[0]), y = p[1] + t * (q[1] - p[1]), z = p[2] + t * (q[2] - p[2]);
        if (z < -SKIN && z > SKIN - thick && is_solid(x, y) && is_solid(x + step, y) && is_solid(x - step, y) && is_solid(x, y + step) && is_solid(x, y - step)) return 0; }
    return 1;
}

/* What a straight step of length l through the air costs. */
static double fare(double l) { return l < bridged - 1e-6 ? l : l + TOLL * (l - bridged) + TOLL * step; }

static double from_box(const Box *b, const double *p, double *at) {
    double s = 0;
    for (int a = 0; a < 3; a++) { at[a] = p[a] < b->lo[a] ? b->lo[a] : p[a] > b->hi[a] ? b->hi[a] : p[a]; s += (p[a] - at[a]) * (p[a] - at[a]); }
    return sqrt(s);
}

/* The conductor a point lies on, or -1. */
static int metal_at(int node, const double *p) {
    int cells = W * H;
    if (node < cells) return copper[0][node];
    if (node < 2 * cells) return copper[1][node - cells];
    if (node < box_base) return -1;
    int *c = &cond[node - box_base];
    if (*c == -2) { *c = -1; int s = square(p[0], p[1]); double at[3];
        for (int k = 0; k < near_count[s]; k++) { Box *b = &boxes[near_list[s][k]]; if (b->metal && from_box(b, p, at) < TOUCH) { *c = b->item; break; } } }
    return *c;
}

static int is_target(int i) { return i != source && (wanted < 0 || i == wanted) && (kind ? domain[i] && net[i] != net[source] : !domain[i]); }

static void reach(int item, double d, int from, const double *at) {
    if (is_target(item) && d < limit && d < best_len[item]) { best_len[item] = (float)d; best_from[item] = from; memcpy(best_end[item], at, sizeof(double) * 3); }
}

/* Whether a point is worth reaching at distance d: nearer than it was, and with room left to reach a conductor asked for. */
static int worth(int node, const double *q, double d, double *rest) {
    if (d >= limit || (stamp[node] == turn && dist[node] <= d + LITTLE)) return 0;
    *rest = 0;
    if (!kind || wanted >= 0) { int c = imax(0, imin(W - 1, (int)lround((q[0] - X0) / step))), r = imax(0, imin(H - 1, (int)lround((q[1] - Y0) / step))); *rest = ahead[r * W + c]; }
    if (d + *rest >= limit) return 0;
    int m = metal_at(node, q);
    return m < 0 || (is_target(m) && d < best_len[m]);
}

static void relax(int from, int node, const double *q, double d) {
    double rest;
    if (!worth(node, q, d, &rest)) return;
    int m = metal_at(node, q);
    if (m >= 0) { reach(m, d, from, q); return; }
    stamp[node] = turn; dist[node] = (float)d; prev[node] = from; push((float)(d + rest), (float)d, node);
}

/* From a point p at distance d, through the air to every surface nearer than the gap; `own` is the box p lies on, -1 the
 * board, -2 a wall, -3 a conductor `metal` whose nearest point each step then starts from. */
static void hop(int from, const double *p, double d, int own, const Box *metal) {
    double lo[3], hi[3], a3[3], q[3], rest;
    for (int a = 0; a < 3; a++) { lo[a] = (metal ? metal->lo[a] : p[a]) - gap; hi[a] = (metal ? metal->hi[a] : p[a]) + gap; }
#define STEP(NODE) do { double l; if (metal) l = from_box(metal, q, a3); else { memcpy(a3, p, sizeof a3); l = sqrt((q[0]-p[0])*(q[0]-p[0]) + (q[1]-p[1])*(q[1]-p[1]) + (q[2]-p[2])*(q[2]-p[2])); } \
        if (l < gap - 1e-6 && worth(NODE, q, d + fare(l) + TIE, &rest) && clear(q, a3, metal_at(NODE, q))) relax(from, NODE, q, d + fare(l) + TIE); } while (0)
    if (own != -1 && own != -2) for (int side = 0; side < 2; side++) {
        q[2] = side ? -thick : 0; if (q[2] <= lo[2] || q[2] >= hi[2]) continue;
        if (side ? hi[2] - gap > -thick + TOUCH : lo[2] + gap < -TOUCH) continue;
        double away = metal ? fmax(0, fmax(metal->lo[2] - q[2], q[2] - metal->hi[2])) : fabs(p[2] - q[2]), r = away < step / 2 && !metal ? 1.5 * step : sqrt(fmax(0, gap * gap - away * away));
        double x0 = (metal ? metal->lo[0] : p[0]) - r, x1 = (metal ? metal->hi[0] : p[0]) + r, y0 = (metal ? metal->lo[1] : p[1]) - r, y1 = (metal ? metal->hi[1] : p[1]) + r;
        for (int j = imax(0, (int)ceil((y0 - Y0) / step)); j <= imin(H - 1, (int)floor((y1 - Y0) / step)); j++) for (int i = imax(0, (int)ceil((x0 - X0) / step)); i <= imin(W - 1, (int)floor((x1 - X0) / step)); i++) {
            int c = j * W + i, node = side * W * H + c; if (!solid[c]) continue;
            q[0] = X0 + i * step; q[1] = Y0 + j * step; STEP(node); }
    }
    if (lo[2] < 0 && hi[2] > -thick && (own != -1 || near_edge[((int)lround((p[1] - Y0) / step)) * W + (int)lround((p[0] - X0) / step)])) {
        double r = own == -1 ? 1.5 * step : gap;
        if (own != -2) for (int by = imax(0, (int)(lo[1] - Y0)); by <= imin(BH - 1, (int)(hi[1] - Y0)); by++) for (int bx = imax(0, (int)(lo[0] - X0)); bx <= imin(BW - 1, (int)(hi[0] - X0)); bx++)
            for (int n = wall_head[by * BW + bx]; n >= 0; n = wall_next[n]) { Wall *w = &walls[wall_of[n]]; int s = n - w->base / (levels + 1);
                q[0] = w->x[s]; q[1] = w->y[s]; if (own == -1 && hypot(q[0] - p[0], q[1] - p[1]) > r) continue;
                for (int k = 0; k <= levels; k++) { q[2] = -thick * k / levels; if (q[2] <= lo[2] || q[2] >= hi[2]) continue;
                    if (own == -1 && fabs(q[2] - p[2]) > TOUCH) continue;
                    int node = 2 * W * H + n * (levels + 1) + k; STEP(node); } }
    }
    int c0 = imax(0, imin(CW - 1, (int)((lo[0] - X0) / CELL))), c1 = imax(0, imin(CW - 1, (int)((hi[0] - X0) / CELL))), r0 = imax(0, imin(CH - 1, (int)((lo[1] - Y0) / CELL))), r1 = imax(0, imin(CH - 1, (int)((hi[1] - Y0) / CELL)));
    if (!metal) { c0 = c1 = imax(0, imin(CW - 1, (int)((p[0] - X0) / CELL))); r0 = r1 = imax(0, imin(CH - 1, (int)((p[1] - Y0) / CELL))); }
    int seen[256], nseen = 0;
    for (int sr = r0; sr <= r1; sr++) for (int sc = c0; sc <= c1; sc++) for (int k = 0; k < near_count[sr * CW + sc]; k++) {
        int id = near_list[sr * CW + sc][k], again = 0; Box *b = &boxes[id];
        if (b->metal || id == own || b->lo[0] > hi[0] || b->hi[0] < lo[0] || b->lo[1] > hi[1] || b->hi[1] < lo[1] || b->lo[2] > hi[2] || b->hi[2] < lo[2]) continue;
        for (int z = 0; z < nseen; z++) if (seen[z] == id) again = 1;
        if (again) continue; if (nseen < 256) seen[nseen++] = id;
        for (int f = 0; f < 6; f++) { int a = f / 2, u = (a + 1) % 3, v = (a + 2) % 3; double plane = f % 2 ? b->hi[a] : b->lo[a];
            double off = metal ? 0 : f % 2 ? p[a] - plane : plane - p[a]; if (plane <= lo[a] || plane >= hi[a] || off < -TOUCH) continue;
            double r = metal ? gap : off < step / 2 ? 1.5 * step : sqrt(fmax(0, gap * gap - off * off)), su = (b->hi[u] - b->lo[u]) / b->nu[f], sv = (b->hi[v] - b->lo[v]) / b->nv[f];
            double u0 = metal ? lo[u] : p[u] - r, u1 = metal ? hi[u] : p[u] + r, v0 = metal ? lo[v] : p[v] - r, v1 = metal ? hi[v] : p[v] + r;
            q[a] = plane;
            for (int j = imax(0, (int)ceil((v0 - b->lo[v]) / sv)); j <= imin(b->nv[f], (int)floor((v1 - b->lo[v]) / sv)); j++) for (int i = imax(0, (int)ceil((u0 - b->lo[u]) / su)); i <= imin(b->nu[f], (int)floor((u1 - b->lo[u]) / su)); i++) {
                q[u] = b->lo[u] + su * i; q[v] = b->lo[v] + sv * j; int node = b->base[f] + j * (b->nu[f] + 1) + i; STEP(node); } }
    }
#undef STEP
}

static void run(void) {
    int cells = W * H; turn++; heap_n = 0;
    ahead = wanted < 0 ? ahead_any : ahead_one;
    if (wanted >= 0 && wanted != ahead_of) { measure_ahead(wanted); ahead_of = wanted; }
    for (int i = 0; i < items; i++) { best_len[i] = 1e9f; best_from[i] = -1; }
    for (int l = 0; l < 2; l++) for (int c = 0; c < cells; c++) if (copper[l][c] == source && ((kind && wanted < 0) || ahead[c] < limit)) {
        int x = c % W, y = c / W, inner = x && y && x < W - 1 && y < H - 1 && copper[l][c - 1] == source && copper[l][c + 1] == source && copper[l][c - W] == source && copper[l][c + W] == source;
        if (inner && !near_count[square(X0 + x * step, Y0 + y * step)]) continue;
        int node = l * cells + c; stamp[node] = turn; dist[node] = 0; prev[node] = -1; push(kind && wanted < 0 ? 0 : ahead[c], 0, node); }
    for (int i = 0; i < nboxes; i++) if (boxes[i].metal && boxes[i].item == source) {
        hop(-1, boxes[i].lo, 0, -3, &boxes[i]);
        for (int j = 0; j < nboxes; j++) if (boxes[j].metal && is_target(boxes[j].item)) { double s = 0, p[3], q[3]; /* the two leads' own nearest points */
            for (int a = 0; a < 3; a++) { double low = fmax(boxes[i].lo[a], boxes[j].lo[a]), high = fmin(boxes[i].hi[a], boxes[j].hi[a]);
                if (low <= high) p[a] = q[a] = (low + high) / 2; else { int above = boxes[j].lo[a] > boxes[i].hi[a]; p[a] = above ? boxes[i].hi[a] : boxes[i].lo[a]; q[a] = above ? boxes[j].lo[a] : boxes[j].hi[a]; s += (p[a] - q[a]) * (p[a] - q[a]); } }
            s = sqrt(s); if (s < gap - 1e-6 && clear(p, q, boxes[j].item)) reach(boxes[j].item, fare(s), -1, q); } }
    while (heap_n) {
        Entry e = pop(); int node = e.node; double d = e.dist, p[3], q[3]; int owner, box, face, iu, iv;
        if (e.key >= limit) break;
        if (e.dist > dist[node]) continue;
        spot(node, p, &owner, &box, &face, &iu, &iv);
        if (node < 2 * cells) {
            int c = node % cells, x = c % W, y = c / W, side = node / cells, many = near_edge[c] ? nsteps : nshort, on_source = copper[side][c] == source;
            q[2] = p[2];
            for (int k = 0; k < many; k++) { int a = steps[k][0], b = steps[k][1], i = x + a, j = y + b; if (i < 0 || j < 0 || i >= W || j >= H || !solid[j * W + i]) continue;
                if (on_source && copper[side][j * W + i] == source) continue;
                double l = hypot(a, b) * step;
                int n = imax(abs(a), abs(b)), met = 0, air = 0; for (int s = 1; s < n && !met; s++) { int at = (y + (int)lround((double)b * s / n)) * W + x + (int)lround((double)a * s / n), z = copper[side][at];
                    if ((z >= 0 && z != source) || (!solid[at] && l >= gap - 1e-6)) met = 1; if (!solid[at]) air = 1; }
                if (met) continue;
                q[0] = X0 + i * step; q[1] = Y0 + j * step; relax(node, side * cells + j * W + i, q, d + (air ? fare(l) : l)); }
            hop(node, p, d, -1, NULL);
        } else if (node < box_base) {
            int k = node - 2 * cells, column = k / (levels + 1), level = k % (levels + 1); Wall *w = &walls[wall_of[column]]; int s = column - w->base / (levels + 1); double rise = thick / levels;
            for (int t = 0; t < nshort; t++) { int j = level + steps[t][1]; if (j < 0 || j > levels) continue; int i = ((s + steps[t][0]) % w->count + w->count) % w->count;
                q[0] = w->x[i]; q[1] = w->y[i]; q[2] = -rise * j; relax(node, 2 * cells + w->base + i * (levels + 1) + j, q, d + hypot(steps[t][0] * step, steps[t][1] * rise)); }
            if (level == 0 || level == levels) for (int j = -1; j <= 1; j++) for (int i = -1; i <= 1; i++) { int x = (int)lround((p[0] - X0) / step) + i, y = (int)lround((p[1] - Y0) / step) + j;
                if (x < 0 || y < 0 || x >= W || y >= H || !solid[y * W + x]) continue;
                q[0] = X0 + x * step; q[1] = Y0 + y * step; q[2] = p[2]; relax(node, (level ? cells : 0) + y * W + x, q, d + hypot(q[0] - p[0], q[1] - p[1])); }
            hop(node, p, d, -2, NULL);
        } else {
            Box *b = &boxes[box]; int a = face / 2, u = (a + 1) % 3, v = (a + 2) % 3, nu = b->nu[face], nv = b->nv[face]; double su = (b->hi[u] - b->lo[u]) / nu, sv = (b->hi[v] - b->lo[v]) / nv;
            q[a] = p[a];
            for (int k = 0; k < nshort; k++) { int i = iu + steps[k][0], j = iv + steps[k][1]; if (i < 0 || j < 0 || i > nu || j > nv) continue;
                int n = imax(abs(steps[k][0]), abs(steps[k][1])), met = 0;
                for (int s = 1; s < n && !met; s++) { int x = iu + (int)lround((double)steps[k][0] * s / n), y = iv + (int)lround((double)steps[k][1] * s / n); double m[3]; m[a] = p[a]; m[u] = b->lo[u] + su * x; m[v] = b->lo[v] + sv * y; if (metal_at(b->base[face] + y * (nu + 1) + x, m) >= 0) met = 1; }
                if (met) continue;
                q[u] = b->lo[u] + su * i; q[v] = b->lo[v] + sv * j; relax(node, b->base[face] + j * (nu + 1) + i, q, d + hypot(steps[k][0] * su, steps[k][1] * sv)); }
            for (int g = 0; g < 6; g++) { int o = g / 2; if (o == a) continue; double plane = g % 2 ? b->hi[o] : b->lo[o]; if (fabs(p[o] - plane) > 1e-9) continue;
                int gu = (o + 1) % 3, i = a == gu ? (face % 2 ? b->nu[g] : 0) : (o == u ? iv : iu), j = a == gu ? (o == u ? iv : iu) : (face % 2 ? b->nv[g] : 0);
                relax(node, b->base[g] + j * (b->nu[g] + 1) + i, p, d); }
            hop(node, p, d, box, NULL);
        }
        int s = square(p[0], p[1]); double at[3];
        for (int k = 0; k < near_count[s]; k++) { Box *b = &boxes[near_list[s][k]]; if (!b->metal || !is_target(b->item)) continue;
            double l = from_box(b, p, at); if (l < gap - 1e-6 && d + fare(l) < best_len[b->item] && clear(p, at, b->item)) reach(b->item, d + fare(l), node, at); }
    }
    for (int i = 0; i < items; i++) if (best_len[i] < limit) {
        int n = 0; for (int k = best_from[i]; k >= 0; k = prev[k]) n++;
        printf("E %d %.5f %d", i, best_len[i], n + 1);
        double p[3]; int owner, b, f, x, y; int *way = need(malloc(sizeof(int) * (n + 1))), m = n;
        for (int k = best_from[i]; k >= 0; k = prev[k]) way[--m] = k;
        for (int k = 0; k < n; k++) { spot(way[k], p, &owner, &b, &f, &x, &y); printf(" %.3f %.3f %.3f %d", p[0], p[1], p[2], owner); }
        printf(" %.3f %.3f %.3f -1\n", best_end[i][0], best_end[i][1], best_end[i][2]); free(way);
    }
    puts("."); fflush(stdout);
}

static void set_boxes(void) {
    for (int k = npainted - 1; k >= 0; k--) copper[painted[k] / (W * H)][painted[k] % (W * H)] = painted_was[k];
    npainted = 0; nboxes = whole(stdin); boxes = need(realloc(boxes, sizeof(Box) * imax(1, nboxes))); total = box_base;
    for (int i = 0; i < CW * CH; i++) near_count[i] = 0;
    for (int i = 0; i < nboxes; i++) {
        Box *b = &boxes[i]; b->metal = whole(stdin); b->item = whole(stdin); b->part = whole(stdin);
        for (int a = 0; a < 3; a++) b->lo[a] = num(stdin);
        for (int a = 0; a < 3; a++) b->hi[a] = num(stdin);
        for (int f = 0; f < 6; f++) { int a = f / 2, u = (a + 1) % 3, v = (a + 2) % 3; b->base[f] = total;
            b->nu[f] = imax(1, (int)ceil((b->hi[u] - b->lo[u]) / step - 1e-6)); b->nv[f] = imax(1, (int)ceil((b->hi[v] - b->lo[v]) / step - 1e-6));
            if (!b->metal) total += (b->nu[f] + 1) * (b->nv[f] + 1); }
        if (b->metal) for (int l = 0; l < 2; l++) { double z = l ? -thick : 0; if (z < b->lo[2] - TOUCH || z > b->hi[2] + TOUCH) continue;
            for (int r = imax(0, (int)ceil((b->lo[1] - Y0) / step - 0.49)); r <= imin(H - 1, (int)floor((b->hi[1] - Y0) / step + 0.49)); r++) for (int c = imax(0, (int)ceil((b->lo[0] - X0) / step - 0.49)); c <= imin(W - 1, (int)floor((b->hi[0] - X0) / step + 0.49)); c++) {
                if (!solid[r * W + c] || copper[l][r * W + c] >= 0) continue;
                if (npainted == painted_room) { painted_room = painted_room * 2 + 1024; painted = need(realloc(painted, sizeof(int) * painted_room)); painted_was = need(realloc(painted_was, sizeof(int) * painted_room)); }
                painted[npainted] = l * W * H + r * W + c; painted_was[npainted++] = -1; copper[l][r * W + c] = b->item; } }
        for (int r = imax(0, (int)floor((b->lo[1] - 2 - Y0) / CELL)); r <= imin(CH - 1, (int)floor((b->hi[1] + 2 - Y0) / CELL)); r++) for (int c = imax(0, (int)floor((b->lo[0] - 2 - X0) / CELL)); c <= imin(CW - 1, (int)floor((b->hi[0] + 2 - X0) / CELL)); c++) {
            int s = r * CW + c; near_list[s] = need(realloc(near_list[s], sizeof(int) * (near_count[s] + 1))); near_list[s][near_count[s]++] = i; }
    }
    if (total > room) { room = total + total / 8; dist = need(realloc(dist, sizeof(float) * room)); prev = need(realloc(prev, sizeof(int) * room)); free(stamp); stamp = need(calloc(room, sizeof(int))); turn = 0;
        cond = need(realloc(cond, sizeof(int) * (room - box_base))); }
    for (int i = 0; i < total - box_base; i++) cond[i] = -2;
}

int main(int argc, char **argv) {
    char word[8];
    if (argc != 2) die("usage: surface_paths_solver SCENE");
    read_scene(argv[1]);
    while (scanf("%7s", word) == 1) {
        if (word[0] == 'S') set_boxes();
        else if (word[0] == 'R') { source = whole(stdin); kind = whole(stdin); limit = num(stdin); gap = num(stdin); bridged = num(stdin); wanted = whole(stdin); if (gap > 2) die("the gap is over 2 mm"); if (source < 0 || source >= items || wanted >= items) die("no such conductor"); run(); }
        else die("an unknown command");
    }
    return 0;
}
