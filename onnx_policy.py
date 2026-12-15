"""ONNX export + runtime for trained PPO policies (Sprint 6 item 4).

Export wraps an SB3 PPO policy's action distribution: outputs are the greedy
`action` (argmax) and the full `probs`, so the runtime can serve either
deterministic evaluation or sampled arena play. The runtime class mimics the
SB3 `predict(obs, deterministic=...) -> (action, None)` interface, so ONNX
brains drop into choose_action/battle exactly like PPO zip brains.
"""

import numpy as np


class _PolicyWrapper:
    """torch module wrapper; built lazily in export_onnx (torch import there)."""

    @staticmethod
    def make(policy):
        import torch

        class Wrapper(torch.nn.Module):
            def __init__(self, policy):
                super().__init__()
                self.policy = policy

            def forward(self, obs):
                distribution = self.policy.get_distribution(obs)
                probs = distribution.distribution.probs
                return torch.argmax(probs, dim=1), probs

        return Wrapper(policy)


def export_onnx(model_path, out_path, opset=14):
    """Export an SB3 PPO zip (with or without .zip) to ONNX. Returns out_path."""
    import torch
    from stable_baselines3 import PPO

    model = PPO.load(model_path, device="cpu")
    model.policy.eval()
    obs_dim = int(np.prod(model.observation_space.shape))
    dummy = torch.zeros((1, obs_dim), dtype=torch.float32)
    wrapper = _PolicyWrapper.make(model.policy)
    kwargs = dict(
        input_names=["obs"],
        output_names=["action", "probs"],
        dynamic_axes={"obs": {0: "batch"}, "action": {0: "batch"}, "probs": {0: "batch"}},
        opset_version=opset,
        do_constant_folding=True,
    )
    try:
        torch.onnx.export(wrapper, (dummy,), out_path, dynamo=False, **kwargs)
    except TypeError:
        torch.onnx.export(wrapper, (dummy,), out_path, **kwargs)
    return out_path


class OnnxPolicy:
    """onnxruntime-backed policy with the SB3 predict interface."""

    def __init__(self, path):
        try:
            import onnxruntime as ort
        except ImportError as exc:
            raise RuntimeError("onnxruntime is not installed - run: python -m pip install onnxruntime") from exc
        self.session = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
        self._input_name = self.session.get_inputs()[0].name

    def predict(self, obs, deterministic=True):
        x = np.asarray(obs, dtype=np.float32).reshape(1, -1)
        action_out, probs_out = self.session.run(None, {self._input_name: x})
        if deterministic:
            action = int(np.asarray(action_out).reshape(-1)[0])
        else:
            probs = np.asarray(probs_out, dtype=np.float64).reshape(-1)
            probs = probs / probs.sum()
            action = int(np.random.choice(len(probs), p=probs))
        return np.array([action]), None
