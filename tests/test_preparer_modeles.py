"""Conversion « poids fp16, calcul fp32 » du script de préparation des modèles (P1.15). Machine de build seulement : `onnx`
n'est pas une dépendance d'exécution, le test est sauté sans lui."""
import sys
from pathlib import Path

import numpy as np
import pytest

onnx = pytest.importorskip("onnx")
ort = pytest.importorskip("onnxruntime")
from onnx import TensorProto, helper, numpy_helper  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from preparer_modeles import poids_fp16  # noqa: E402


def petit_modele(w: np.ndarray, b: np.ndarray):
    """x (1, 64) @ w (64, 32) + b (32,) -> y ; un Cast fp32 déjà présent après le MatMul, comme dans les graphes XLM-R."""
    g = helper.make_graph(
        [helper.make_node("MatMul", ["x", "w"], ["m"]), helper.make_node("Add", ["m", "b"], ["a"]),
         helper.make_node("Cast", ["a"], ["y"], to=TensorProto.FLOAT)],
        "petit", [helper.make_tensor_value_info("x", TensorProto.FLOAT, [1, 64])],
        [helper.make_tensor_value_info("y", TensorProto.FLOAT, [1, 32])],
        [numpy_helper.from_array(w, "w"), numpy_helper.from_array(b, "b")])
    return helper.make_model(g, opset_imports=[helper.make_opsetid("", 17)], ir_version=8)


def executer(m, x):
    s = ort.InferenceSession(m.SerializeToString(), providers=["CPUExecutionProvider"])
    return s.run(None, {"x": x})[0]


def test_poids_fp16_charge_et_reste_proche():
    rng = np.random.default_rng(0)
    w, b = rng.normal(size=(64, 32)).astype(np.float32), rng.normal(size=(32,)).astype(np.float32)
    x = rng.normal(size=(1, 64)).astype(np.float32)
    m = petit_modele(w, b)
    ref = executer(m, x)
    m16 = poids_fp16(petit_modele(w, b))
    types = {i.name: i.data_type for i in m16.graph.initializer}
    assert types["w__fp16"] == TensorProto.FLOAT16          # le grand tenseur est stocké en fp16
    assert types["b"] == TensorProto.FLOAT                   # le petit reste en fp32
    assert np.allclose(executer(m16, x), ref, atol=5e-2, rtol=5e-3)


def test_poids_hors_plage_fp16_reste_fp32():
    w = np.full((64, 32), 7e4, dtype=np.float32)             # déborderait de la plage fp16 (65 504)
    m16 = poids_fp16(petit_modele(w, np.zeros(32, dtype=np.float32)))
    assert {i.name: i.data_type for i in m16.graph.initializer}["w"] == TensorProto.FLOAT
