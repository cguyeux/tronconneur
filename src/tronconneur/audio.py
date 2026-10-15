"""Lecture et écriture audio par PyAV (FFmpeg embarqué dans la roue) : aucun ffmpeg système requis, sur aucun système.

PyAV décode l'A-law 8 kHz des enregistrements de centres d'appel (que le module `wave` refuse), le mp3, le flac,
l'ogg et l'opus. Les signaux sont rendus mono en float32 ; un enregistrement stéréo est mixé (le corpus 911 est en
« dual-mono » : les deux voix sont déjà sur chaque canal).
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

SR = 16000
EXTENSIONS = {".wav", ".mp3", ".flac", ".ogg", ".opus", ".m4a", ".aac", ".wma", ".amr"}


def charger(chemin: str | Path, sr: int | None = SR) -> tuple[np.ndarray, int]:
    """Décode un fichier en mono float32. `sr=None` garde la fréquence d'origine. Rend (signal, fréquence)."""
    import av
    with av.open(str(chemin)) as c:
        flux = c.streams.audio[0]
        cible = sr or flux.codec_context.sample_rate or flux.rate
        rs = av.AudioResampler(format="flt", layout="mono", rate=cible)
        morceaux = []
        for trame in c.decode(flux):
            for t in rs.resample(trame):
                morceaux.append(t.to_ndarray().reshape(-1))
        for t in rs.resample(None):
            morceaux.append(t.to_ndarray().reshape(-1))
    x = np.concatenate(morceaux).astype(np.float32) if morceaux else np.zeros(0, np.float32)
    return x, int(cible)


def reechantillonner(x: np.ndarray, sr_in: int, sr_out: int) -> np.ndarray:
    """Rééchantillonne un signal mono float32 par le rééchantillonneur de FFmpeg (filtre de qualité, sans scipy)."""
    if sr_in == sr_out or len(x) == 0:
        return x.astype(np.float32)
    import av
    rs = av.AudioResampler(format="flt", layout="mono", rate=sr_out)
    morceaux = []
    pas = 1 << 16
    for i in range(0, len(x), pas):
        bloc = np.ascontiguousarray(x[i:i + pas], dtype=np.float32).reshape(1, -1)
        trame = av.AudioFrame.from_ndarray(bloc, format="flt", layout="mono")
        trame.sample_rate = sr_in
        trame.pts = None
        for t in rs.resample(trame):
            morceaux.append(t.to_ndarray().reshape(-1))
    for t in rs.resample(None):
        morceaux.append(t.to_ndarray().reshape(-1))
    return np.concatenate(morceaux).astype(np.float32) if morceaux else np.zeros(0, np.float32)


def duree(chemin: str | Path) -> float:
    """Durée en secondes, lue dans l'en-tête quand il la porte, sinon par décodage."""
    import av
    try:
        with av.open(str(chemin)) as c:
            if c.duration:
                return c.duration / 1_000_000
            f = c.streams.audio[0]
            if f.duration and f.time_base:
                return float(f.duration * f.time_base)
    except Exception:
        pass
    x, sr = charger(chemin, None)
    return len(x) / sr


def ecrire(chemin: str | Path, x: np.ndarray, sr: int) -> None:
    """Écrit un tronçon mono : WAV PCM 16 bits ou MP3 selon l'extension."""
    chemin = Path(chemin)
    x = np.clip(np.asarray(x, dtype=np.float32), -1.0, 1.0)
    if chemin.suffix.lower() == ".mp3":
        _ecrire_mp3(chemin, x, sr)
    else:
        import soundfile as sf
        sf.write(str(chemin), x, sr, subtype="PCM_16")


def _ecrire_mp3(chemin: Path, x: np.ndarray, sr: int) -> None:
    import av
    if sr not in (8000, 11025, 12000, 16000, 22050, 24000, 32000, 44100, 48000):
        x, sr = reechantillonner(x, sr, 16000), 16000
    with av.open(str(chemin), "w", format="mp3") as c:
        flux = c.add_stream("libmp3lame" if "libmp3lame" in av.codecs_available else "mp3", rate=sr, layout="mono")
        flux.bit_rate = 64000
        taille = flux.codec_context.frame_size or 1152
        pts = 0
        for i in range(0, len(x), taille):
            bloc = np.ascontiguousarray(x[i:i + taille]).reshape(1, -1)
            trame = av.AudioFrame.from_ndarray(bloc, format="fltp", layout="mono")
            trame.sample_rate = sr
            trame.pts = pts
            pts += bloc.shape[1]
            for p in flux.encode(trame):
                c.mux(p)
        for p in flux.encode(None):
            c.mux(p)
