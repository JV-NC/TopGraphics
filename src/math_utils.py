"""
================================================================================
TopGraphics | math_utils.py
Utilitários matemáticos puros (sem OpenGL):
  - Álgebra vetorial: normalização de vetores e cálculo de normais de faces.
  - Sombra Projetada Planar: construção da Matriz Homogênea 4x4 de projeção
    de sombra (Blinn / OpenGL) para luzes direcionais (w=0) ou pontuais (w=1).
  - Curvas e Superfícies de Bézier (Polinômios de Bernstein de grau 3):
      * Curvas de Bézier Cúbicas (usadas nos rastros de ponta de asa e arcos).
      * Conversão Catmull-Rom -> Bézier Cúbica (continuidade C1 em trajetórias).
      * Superfície de Bézier Bicúbica 4x4 (usada no canopy em bolha do F-14).
Módulo-folha: pode ser importado por qualquer outro sem gerar dependência circular.
================================================================================
"""

import numpy as np


def normalize(v):
    """Normaliza um vetor 3D."""
    v = np.asarray(v, dtype=np.float32)
    norm = np.linalg.norm(v)
    return v / norm if norm > 1e-8 else v


def compute_normal(p1, p2, p3):
    """Calcula o vetor normal unitário de um triângulo (p1, p2, p3) para iluminação."""
    u = np.array(p2, dtype=np.float32) - np.array(p1, dtype=np.float32)
    v = np.array(p3, dtype=np.float32) - np.array(p1, dtype=np.float32)
    n = np.cross(u, v)
    return normalize(n)


# ==============================================================================
# MATRIZ DE PROJEÇÃO PLANAR DE SOMBRA (4x4 OPENGL COLUMN-MAJOR)
# ==============================================================================

def build_planar_shadow_matrix(plane_normal, plane_point, light_pos):
    """
    Constrói a matriz homogênea 4x4 de projeção planar de sombra (OpenGL column-major)
    que projeta qualquer vértice 3D sobre o plano definido por (plane_normal, plane_point)
    a partir da fonte luminosa homogênea light_pos = (Lx, Ly, Lz, Lw):
      - Lw = 0.0: luz direcional (Sol/Lua no infinito, apontando PARA a fonte).
      - Lw = 1.0: luz pontual (posição 3D finita).

    Equação do plano: A*x + B*y + C*z + D = 0, com (A, B, C) = normal unitária e
    D = -dot(normal, plane_point).
    Retorna None caso a luz esteja paralela ou abaixo do plano (dot <= 1e-4).
    """
    n = normalize(np.asarray(plane_normal, dtype=np.float32))
    pt = np.asarray(plane_point, dtype=np.float32)
    a, b, c = float(n[0]), float(n[1]), float(n[2])
    d = -(a * float(pt[0]) + b * float(pt[1]) + c * float(pt[2]))

    if len(light_pos) == 3:
        lx, ly, lz, lw = float(light_pos[0]), float(light_pos[1]), float(light_pos[2]), 0.0
    else:
        lx, ly, lz, lw = (
            float(light_pos[0]),
            float(light_pos[1]),
            float(light_pos[2]),
            float(light_pos[3]),
        )

    dot = a * lx + b * ly + c * lz + d * lw
    if dot <= 1e-4:
        return None

    # Matriz matemática (row-major para v' = M @ v):
    m_math = np.array([
        [dot - lx * a, -lx * b,       -lx * c,       -lx * d],
        [-ly * a,      dot - ly * b,  -ly * c,       -ly * d],
        [-lz * a,      -lz * b,       dot - lz * c,  -lz * d],
        [-lw * a,      -lw * b,       -lw * c,       dot - lw * d],
    ], dtype=np.float32)

    # Transpõe para layout column-major esperado por glMultMatrixf
    return np.ascontiguousarray(m_math.T, dtype=np.float32)


# ==============================================================================
# CURVAS DE BÉZIER CÚBICAS E SUPERFÍCIES DE BÉZIER BICÚBICAS (BERNSTEIN GRAU 3)
# ==============================================================================

def bernstein_cubic(t):
    """
    Avalia os 4 polinômios base de Bernstein de grau 3 para t (escalar ou array NumPy):
      B0(t) = (1 - t)^3
      B1(t) = 3 * (1 - t)^2 * t
      B2(t) = 3 * (1 - t) * t^2
      B3(t) = t^3
    """
    u = 1.0 - t
    b0 = u * u * u
    b1 = 3.0 * u * u * t
    b2 = 3.0 * u * t * t
    b3 = t * t * t
    return b0, b1, b2, b3


def cubic_bezier_point(p0, p1, p2, p3, t):
    """Avalia um único ponto P(t) em uma Curva de Bézier Cúbica 3D para t em [0, 1]."""
    b0, b1, b2, b3 = bernstein_cubic(float(t))
    return (
        b0 * np.asarray(p0, dtype=np.float32)
        + b1 * np.asarray(p1, dtype=np.float32)
        + b2 * np.asarray(p2, dtype=np.float32)
        + b3 * np.asarray(p3, dtype=np.float32)
    )


def sample_cubic_bezier(p0, p1, p2, p3, steps=8, include_endpoint=True):
    """
    Amostra de forma vetorizada uma Curva de Bézier Cúbica definida por (p0, p1, p2, p3).
    Retorna array NumPy shape (N, 3) em float32.
    """
    n_pts = max(2, int(steps) + 1)
    ts = np.linspace(0.0, 1.0, n_pts, endpoint=include_endpoint, dtype=np.float32)
    b0, b1, b2, b3 = bernstein_cubic(ts)
    p0a = np.asarray(p0, dtype=np.float32)
    p1a = np.asarray(p1, dtype=np.float32)
    p2a = np.asarray(p2, dtype=np.float32)
    p3a = np.asarray(p3, dtype=np.float32)
    return (
        b0[:, None] * p0a
        + b1[:, None] * p1a
        + b2[:, None] * p2a
        + b3[:, None] * p3a
    ).astype(np.float32)


def catmull_rom_to_cubic_bezier(pm1, p0, p1, p2, tension=0.5):
    """
    Converte um segmento de trajetória Catmull-Rom (pm1, p0, p1, p2) em 4 pontos
    de controle de Curva de Bézier Cúbica (P0, C1, C2, P3) com continuidade C1:
      C1 = p0 + (tension / 3) * (p1 - pm1)
      C2 = p1 - (tension / 3) * (p2 - p0)
    """
    pm1 = np.asarray(pm1, dtype=np.float32)
    p0 = np.asarray(p0, dtype=np.float32)
    p1 = np.asarray(p1, dtype=np.float32)
    p2 = np.asarray(p2, dtype=np.float32)
    scale = float(tension) / 3.0
    c1 = p0 + scale * (p1 - pm1)
    c2 = p1 - scale * (p2 - p0)
    return p0, c1, c2, p1


def evaluate_bicubic_bezier_surface(ctrl_grid, u_steps=14, v_steps=8):
    """
    Avalia uma Superfície de Bézier Bicúbica S(u, v) definida por uma malha 4x4
    de pontos de controle 3D (shape (4, 4, 3)):
      S(u, v) = sum_{i=0..3} sum_{j=0..3} B_i^3(u) * B_j^3(v) * P[i, j]

    Também calcula as derivadas parciais analíticas dS/du e dS/dv para obter
    normais suaves exatas em cada vértice da superfície (N = normalize(dS/du x dS/dv)).
    Retorna (vertices, normals) com shape (u_steps + 1, v_steps + 1, 3).
    """
    P = np.asarray(ctrl_grid, dtype=np.float32)
    if P.shape != (4, 4, 3):
        raise ValueError(f"ctrl_grid deve ter shape (4, 4, 3); recebido {P.shape}")

    us = np.linspace(0.0, 1.0, int(u_steps) + 1, dtype=np.float32)
    vs = np.linspace(0.0, 1.0, int(v_steps) + 1, dtype=np.float32)

    bu = np.stack(bernstein_cubic(us), axis=1)  # (Nu, 4)
    bv = np.stack(bernstein_cubic(vs), axis=1)  # (Nv, 4)

    # Derivadas dos polinômios de Bernstein de grau 3:
    def _dbernstein(t):
        u = 1.0 - t
        return np.stack([
            -3.0 * u * u,
             3.0 * u * u - 6.0 * u * t,
             6.0 * u * t - 3.0 * t * t,
             3.0 * t * t,
        ], axis=1)

    dbu = _dbernstein(us)  # (Nu, 4)
    dbv = _dbernstein(vs)  # (Nv, 4)

    # Contração tensorial vetorizada: S[iu, iv, xyz] = sum_{i,j} bu[iu,i] * bv[iv,j] * P[i,j,xyz]
    verts = np.einsum("ui,vj,ijk->uvk", bu, bv, P).astype(np.float32)
    du_vec = np.einsum("ui,vj,ijk->uvk", dbu, bv, P).astype(np.float32)
    dv_vec = np.einsum("ui,vj,ijk->uvk", bu, dbv, P).astype(np.float32)

    normals = np.cross(du_vec, dv_vec).astype(np.float32)
    norms = np.linalg.norm(normals, axis=-1, keepdims=True)
    safe = norms > 1e-6
    normals = np.where(safe, normals / np.where(safe, norms, 1.0), np.array([0.0, 1.0, 0.0], dtype=np.float32))
    return verts, normals
