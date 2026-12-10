"""가우시안 HMM — 스케일링 전향·후향 + EM. 패키지 설치 없이 numpy/scipy 만.

연구 코드(Claude outputs/regime_hmm_20261209/ghmm.py)와 같은 계산이고, 시작값을 직접 줄 수 있게(init) 한 것만 다르다.
"""
import numpy as np
from scipy.stats import multivariate_normal as mvn


def _logb(X, mu, cov):
    return np.column_stack([mvn.logpdf(X, mu[k], cov[k], allow_singular=True) for k in range(len(mu))])


def _fb(logb, pi, A):
    T, K = logb.shape
    m = logb.max(1, keepdims=True); b = np.exp(logb - m)
    al = np.empty((T, K)); c = np.empty(T)
    a = pi * b[0]; c[0] = a.sum(); al[0] = a / c[0]
    for t in range(1, T):
        a = (al[t - 1] @ A) * b[t]; c[t] = a.sum(); al[t] = a / c[t]
    be = np.empty((T, K)); be[-1] = 1.0
    for t in range(T - 2, -1, -1):
        be[t] = (A @ (b[t + 1] * be[t + 1])) / c[t + 1]
    return al, be, b, c, np.log(c).sum() + m.sum()


def _init_random(X, K, rng, ridge, stay0):
    T, D = X.shape
    cen = [X[rng.integers(T)]]                       # k-means++ 식 초기 중심
    for _ in range(1, K):
        d2 = np.min([((X - c_) ** 2).sum(1) for c_ in cen], axis=0)
        cen.append(X[rng.choice(T, p=d2 / d2.sum())])
    lab = np.argmin([((X - c_) ** 2).sum(1) for c_ in cen], axis=0)
    mu = np.array([X[lab == k].mean(0) if (lab == k).sum() > D else X[rng.integers(T)] for k in range(K)])
    cov = np.array([np.cov(X.T) + ridge * np.eye(D) for _ in range(K)])
    A = np.full((K, K), (1 - stay0) / max(K - 1, 1)); np.fill_diagonal(A, stay0 if K > 1 else 1.0)
    return np.full(K, 1 / K), A, mu, cov


def fit(X, K, seed=0, init=None, n_iter=1000, tol=1e-7, ridge=1e-3, stay0=0.97, diag=True):
    """init = dict(pi, A, mu, cov) 이면 그 값에서 출발 (직전 모델 이어 받기)."""
    T, D = X.shape
    if init is None:
        pi, A, mu, cov = _init_random(X, K, np.random.default_rng(seed), ridge, stay0)
    else:
        pi, A, mu, cov = (np.array(init[k], dtype=float).copy() for k in ("pi", "A", "mu", "cov"))
    prev = -np.inf
    for it in range(n_iter):
        al, be, b, c, ll = _fb(_logb(X, mu, cov), pi, A)
        g = al * be; g /= g.sum(1, keepdims=True)
        xi = (al[:-1, :, None] * A[None] * (b[1:] * be[1:])[:, None, :] / c[1:, None, None]).sum(0)
        pi = g[0] + 1e-9; pi /= pi.sum(); A = xi / xi.sum(1, keepdims=True)
        w = g.sum(0) + 1e-9; mu = (g.T @ X) / w[:, None]
        for k in range(K):
            Xc = X - mu[k]; cov[k] = (g[:, k, None] * Xc).T @ Xc / w[k] + ridge * np.eye(D)
            if diag:
                cov[k] = np.diag(np.diag(cov[k]))
        if ll - prev < tol * abs(ll):
            break
        prev = ll
    return dict(pi=pi, A=A, mu=mu, cov=cov, ll=float(ll), iters=it + 1, K=K, D=D, seed=seed if init is None else "warm")


def filtered(X, m):
    """실시간 필터 확률 P(상태 | 그날까지의 재료) — T×K."""
    al, *_ = _fb(_logb(X, m["mu"], m["cov"]), m["pi"], m["A"])
    return al
