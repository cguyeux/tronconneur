"""`python -m tronconneur` : point d'entrée des lanceurs de l'archive (Lancer.bat, Lancer.command, lancer.sh)."""
import os

os.environ.setdefault("HF_HUB_OFFLINE", "1")              # jamais de réseau : tous les modèles sont embarqués

from .cuda import precharger  # noqa: E402

precharger()                                               # pack GPU éventuel, avant tout chargement de CTranslate2

from .cli import main  # noqa: E402

raise SystemExit(main())
