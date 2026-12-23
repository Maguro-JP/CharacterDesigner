"""ここの試験は AtelIer（0.1.512 以上）と一緒に流す。AtelIer の無い所で pytest を流したときは集めない（流し方は README と docs）"""
from importlib.util import find_spec

collect_ignore_glob = [] if find_spec("atelier") and find_spec("atelier.specialties") else ["test_*.py"]  # no-fake: ignore（AtelIer の無い所では動かせない試験。AtelIer の CI が毎回流す）
