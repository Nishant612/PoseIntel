import torch
from torch import nn
from config import FEATURE_SIZE, NUM_CLASSES, DROPOUT_RATE


class PostureClassifier(nn.Module):

    def __init__(self):
        super().__init__()
        self.network = nn.Sequential(
            nn.Linear(FEATURE_SIZE, 256),
            nn.ReLU(),
            nn.Dropout(DROPOUT_RATE),
            nn.Linear(256, 128),
            nn.ReLU(),
            nn.Linear(128, NUM_CLASSES),
        )

    def forward(self, x):
        return self.network(x)


class Classifier:
    def __init__(self, path: str):
        self.model = PostureClassifier()
        self.model.load_state_dict(torch.load(path, map_location="cpu", weights_only=True))
        self.model.eval()

    @torch.no_grad()
    def probabilities(self, features: list[float]):
        logits = self.model(torch.tensor([features], dtype=torch.float32))
        probs = torch.softmax(logits, dim=1)
        return probs[0].numpy()

    def __call__(self, features: list[float]) -> tuple[int, float]:
        probs = self.probabilities(features)
        return int(probs.argmax()), float(probs.max())
