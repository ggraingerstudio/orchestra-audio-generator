"""Find the moments in a video that want sound: scene cuts and motion peaks.

ffmpeg decodes the video as tiny grey frames (128x72); the mean change between frames is the
motion curve. Cuts are frames where the picture jumps far more than the motion around it;
peaks are local highs of the curve, well above its typical level. Detection is pure numpy on
the curve, so it is tested without a video.
"""
import json
import subprocess
from pathlib import Path

import numpy as np

W, H = 128, 72


def ffprobe(ffmpeg_path):
    p = Path(ffmpeg_path)
    return str(p.with_name(p.name.replace('ffmpeg', 'ffprobe')))


def probe(ffmpeg_path, video):
    out = subprocess.run([ffprobe(ffmpeg_path), '-v', 'error', '-select_streams', 'v:0', '-show_entries',
                          'stream=r_frame_rate:format=duration', '-of', 'json', str(video)],
                         check=True, capture_output=True, text=True).stdout
    info = json.loads(out)
    num, den = info['streams'][0]['r_frame_rate'].split('/')
    return float(info['format']['duration']), float(num) / float(den)


def motion_curve(ffmpeg_path, video, fps):
    """Mean absolute change between consecutive frames, 0-1, one value per frame (first is 0)."""
    raw = subprocess.run([ffmpeg_path, '-v', 'error', '-i', str(video), '-vf', f'fps={fps},scale={W}:{H},format=gray',
                          '-f', 'rawvideo', '-pix_fmt', 'gray', '-'], check=True, capture_output=True).stdout
    frames = np.frombuffer(raw, np.uint8).reshape(-1, H, W).astype(np.float32) / 255
    if len(frames) < 2:
        return np.zeros(len(frames))
    return np.concatenate([[0.0], np.abs(np.diff(frames, axis=0)).mean(axis=(1, 2))])


def find_moments(curve, fps, cut_ratio=4.0, min_gap=0.2, spread=1.5):
    """Cuts and motion peaks from a motion curve.

    A cut is a frame whose change is at least cut_ratio times both of its neighbours and the
    median around it (a one-frame jump, not a fast move). A peak is a local maximum of the smoothed curve above
    median + spread * MAD of the whole curve, at least min_gap seconds from a stronger one.
    """
    c = np.asarray(curve, float)
    n = len(c)
    cuts = []
    for i in range(1, n):
        around = np.concatenate([c[max(0, i - 6):i], c[i + 1:i + 7]])
        # a cut is one frame: the frames either side must be quiet too, or it is fast motion
        ref = max(np.median(around) if len(around) else 0, c[i - 1], c[i + 1] if i + 1 < n else 0)
        if c[i] > 0.04 and c[i] >= cut_ratio * max(ref, 0.005):
            if not cuts or (i - cuts[-1]) / fps >= min_gap:
                cuts.append(i)
    sm = np.convolve(c, np.ones(3) / 3, mode='same')
    for i in cuts:  # a cut is its own moment, not motion
        sm[max(0, i - 1):i + 2] = 0
    med = np.median(sm)
    floor = med + spread * np.median(np.abs(sm - med)) + 1e-4
    cand = [i for i in range(1, n - 1) if sm[i] > floor and sm[i] >= sm[i - 1] and sm[i] >= sm[i + 1]]
    cand.sort(key=lambda i: -sm[i])
    gap = int(round(min_gap * fps))
    peaks = []
    for i in cand:
        if all(abs(i - j) > gap for j in peaks):
            peaks.append(i)
    top = float(sm.max()) or 1.0
    return dict(
        cuts=[round(i / fps, 3) for i in cuts],
        peaks=[dict(t=round(i / fps, 3), strength=round(float(sm[i]) / top, 3)) for i in sorted(peaks)],
    )


def analyze(ffmpeg_path, video):
    duration, fps = probe(ffmpeg_path, video)
    curve = motion_curve(ffmpeg_path, video, fps)
    return dict(duration=round(duration, 3), fps=fps, **find_moments(curve, fps))


def frames_at(ffmpeg_path, video, times, out_dir, width=480):
    """Save one JPEG per time (for the model to look at). Returns the paths written."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for t in times:
        p = out_dir / f'{t:08.3f}.jpg'
        subprocess.run([ffmpeg_path, '-v', 'error', '-y', '-ss', f'{t:.3f}', '-i', str(video), '-frames:v', '1',
                        '-vf', f'scale={width}:-2', '-q:v', '4', str(p)], check=True)
        paths.append(p)
    return paths
