"""Dixon-Coles / Poisson soccer model: fit (lam_h, lam_a) to 1X2 + O/U 2.5 consensus, price derivative markets."""
import numpy as np
from scipy.optimize import minimize
from scipy.stats import poisson
N = 11
def grid(lh, la, rho=-0.05):
    i = np.arange(N)
    P = np.outer(poisson.pmf(i, lh), poisson.pmf(i, la))
    # Dixon-Coles low-score correction
    P[0, 0] *= 1 - lh * la * rho; P[0, 1] *= 1 + lh * rho; P[1, 0] *= 1 + la * rho; P[1, 1] *= 1 - rho
    return P / P.sum()
I, J = np.meshgrid(np.arange(N), np.arange(N), indexing='ij')
def probs(P):
    return dict(home=P[I > J].sum(), draw=P[I == J].sum(), away=P[I < J].sum())
def p_over(P, L, who='all'):
    T = I + J if who == 'all' else (I if who == 'home' else J)
    return P[T > L].sum()
def p_btts(P): return P[(I >= 1) & (J >= 1)].sum()
def p_cover(P, L, home=True):  # team covers -L (wins by more than L); L may be negative (+handicap)
    D = (I - J) if home else (J - I)
    return P[D > L].sum()
def fit(h, d, a, o25=None, rho=-0.05):
    s = h + d + a; h, d, a = h / s, d / s, a / s
    def loss(x):
        lh, la = np.exp(x); P = grid(lh, la, rho); pr = probs(P)
        l = (pr['home'] - h) ** 2 + (pr['draw'] - d) ** 2 + (pr['away'] - a) ** 2
        if o25 is not None: l += 1.5 * (p_over(P, 2.5) - o25) ** 2
        return l
    best = None
    for x0 in ([0.3, 0.1], [0.1, 0.3], [0.5, -0.2], [-0.2, 0.5]):
        r = minimize(loss, np.array(x0), method='Nelder-Mead', options=dict(xatol=1e-5, fatol=1e-10, maxiter=600))
        if best is None or r.fun < best.fun: best = r
    lh, la = np.exp(best.x); return lh, la, best.fun
