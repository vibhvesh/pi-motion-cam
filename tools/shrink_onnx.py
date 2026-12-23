#!/usr/bin/env python3
"""Store an ONNX model's float32 weights as float16 + a Cast node: half the download, and the runtime still computes in float32
(ONNX Runtime folds the casts when it loads the model). Used once to make docs/models/*.onnx.   python tools/shrink_onnx.py in.onnx out.onnx"""
import sys

import numpy as np
import onnx
from onnx import TensorProto, helper, numpy_helper

m = onnx.load(sys.argv[1])
g, casts = m.graph, []
for init in g.initializer:
    if init.data_type != TensorProto.FLOAT or np.prod(init.dims) < 256:
        continue
    a = numpy_helper.to_array(init)
    if np.abs(a).max() > 60000:
        continue
    name = init.name
    init.CopyFrom(numpy_helper.from_array(a.astype(np.float16), name + "_f16"))
    casts.append(helper.make_node("Cast", [name + "_f16"], [name], name=name + "_cast", to=TensorProto.FLOAT))
names = {i.name[:-4] for i in g.initializer if i.name.endswith("_f16")}
for vi in [v for v in g.input if v.name in names]:      # old exporters list the weights as graph inputs too
    g.input.remove(vi)
nodes = casts + list(g.node)
del g.node[:]
g.node.extend(nodes)
onnx.save(m, sys.argv[2])
print(sys.argv[2], len(casts), "weights halved")
