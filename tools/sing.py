"""Make sung versions of the rhymes and chanted versions of the slokas.

Each word is spoken by a Piper neural voice, then re-timed and re-pitched onto the
song's melody with the WORLD vocoder (pyworld), and mixed with a simple backing track
(chords, bass and beat for rhymes; a tanpura-style drone for slokas).

Output: songs/<slug>.mp3 and songs/index.json with the timing of every syllable/line,
which the app uses for karaoke highlighting and for "learn line by line".

Run by .github/workflows/sing.yml (needs internet to download the voices).
"""
import json, os, re, sys, subprocess, unicodedata, wave, io
import numpy as np
import pyworld as pw
from piper import PiperVoice
from piper.config import SynthesisConfig

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'songs')
SR = 22050
BEAT = 0.52          # seconds per beat for rhymes (same as the app)
CHANT_BEAT = 0.32    # seconds per short syllable for slokas
FRAME = 5.0          # WORLD frame period, ms
INDIAN = os.environ.get('ACCENT', 'indian') == 'indian'


def slug(t):
    return re.sub(r'[^a-z0-9]+', '-', t.lower()).strip('-')


def note_hz(n):
    m = re.match(r'^([A-G])(#?)(\d)$', n)
    semi = {'C': 0, 'D': 2, 'E': 4, 'F': 5, 'G': 7, 'A': 9, 'B': 11}[m.group(1)] + (1 if m.group(2) else 0)
    midi = semi + 12 * (int(m.group(3)) + 1)
    return 440.0 * 2 ** ((midi - 69) / 12)


# ---- Indian English: English words are converted to sounds (IPA) and spoken by the Hindi voice,
# with the usual Indian English sound changes (retroflex t/d, tapped r, v for w, and so on).
from piper.phonemize_espeak import EspeakPhonemizer
import piper as _piper
_EN = EspeakPhonemizer(os.path.join(os.path.dirname(_piper.__file__), 'espeak-ng-data'))
IN_MULTI = [('dʒ', 'ɟ'), ('tʃ', 'c'), ('oʊ', 'oː'), ('əʊ', 'oː'), ('eɪ', 'eː'), ('aɪ', 'ʌɪ'), ('aʊ', 'ʌʊ'), ('ɔɪ', 'ɔːɪ'),
            ('ɑːɹ', 'aːɾ'), ('ɑː', 'aː'), ('ɔːɹ', 'ɔːɾ'), ('ɪɹ', 'iːɾ'), ('ɛɹ', 'eːɾ'), ('ʊɹ', 'uːɾ'), ('ɚ', 'əɾ'), ('ɝ', 'əɾ'), ('ɜː', 'əɾ')]
IN_ONE = {'t': 'ʈ', 'd': 'ɖ', 'ɹ': 'ɾ', 'θ': 'tʰ', 'ð': 'd', 'w': 'ʋ', 'v': 'ʋ', 'æ': 'ɛː', 'ɑ': 'aː', 'ɒ': 'ɔ',
          'ɐ': 'ə', 'ɫ': 'l', 'ʲ': '', 'ɔ': 'ɔː', 'ᵻ': 'ɪ', 'ɛ': 'eː'}


def indian_phonemes(word, allowed):
    ipa = ''.join(''.join(x) for x in _EN.phonemize('en-us', word))
    ipa = ipa.replace('ɾ', 'ʈ')  # American flap t ("little") -> Indian retroflex t
    for a, b in IN_MULTI:
        ipa = ipa.replace(a, b)
    ipa = ''.join(IN_ONE.get(ch, ch) for ch in ipa)
    while 'ːː' in ipa:
        ipa = ipa.replace('ːː', 'ː')
    return [c for c in ipa if c in allowed]


class Voice:
    def __init__(self, path, length_scale=1.0):
        self.v = PiperVoice.load(path)
        self.sr = self.v.config.sample_rate
        self.cfg = SynthesisConfig(length_scale=length_scale, noise_scale=0.5, noise_w_scale=0.6)

    def say_english_indian(self, word):
        allowed = set(self.v.config.phoneme_id_map)
        ph = indian_phonemes(word, allowed)
        if not ph:
            return self.say(word)
        a = np.asarray(self.v.phoneme_ids_to_audio(self.v.phonemes_to_ids(ph), self.cfg), dtype=np.float64)
        return self._fix(a, self.sr)

    def say(self, text):
        buf = io.BytesIO()
        with wave.open(buf, 'wb') as w:
            self.v.synthesize_wav(text, w, syn_config=self.cfg)
        buf.seek(0)
        with wave.open(buf, 'rb') as r:
            a = np.frombuffer(r.readframes(r.getnframes()), dtype=np.int16).astype(np.float64) / 32768
            sr = r.getframerate()
        return self._fix(a, sr)

    def _fix(self, a, sr):
        if sr != SR:
            a = np.interp(np.arange(0, len(a), sr / SR), np.arange(len(a)), a)
        # trim silence
        env = np.abs(a) > 0.01
        if env.any():
            i, j = np.argmax(env), len(a) - np.argmax(env[::-1])
            a = a[max(0, i - 200): min(len(a), j + 200)]
        return a


def sing_word(audio, notes, vib=True):
    """notes: list of (hz, seconds). Returns audio of total duration, following the notes."""
    total = sum(d for _, d in notes)
    x = np.ascontiguousarray(audio)
    f0, t = pw.harvest(x, SR, f0_floor=70, f0_ceil=600, frame_period=FRAME)
    sp = pw.cheaptrick(x, f0, t, SR)
    ap = pw.d4c(x, f0, t, SR)
    n_in = len(f0)
    n_out = max(2, int(round(total * 1000 / FRAME)))
    voiced = f0 > 0
    # keep consonants (unvoiced frames) near their natural length; voiced frames absorb the stretch
    u = int((~voiced).sum())
    v = n_in - u
    u_keep = min(u, int(n_out * 0.45))
    rate_u = u_keep / u if u else 1
    rate_v = (n_out - u_keep) / v if v else 1
    w = np.where(voiced, rate_v, rate_u)
    cum = np.concatenate([[0], np.cumsum(w)])
    cum = cum / cum[-1] * n_out
    src = np.interp(np.arange(n_out) + 0.5, cum, np.arange(n_in + 1)) - 0.5
    src = np.clip(src, 0, n_in - 1)
    idx = np.round(src).astype(int)
    sp2 = sp[idx]
    ap2 = ap[idx]
    v2 = voiced[idx]
    # target pitch per output frame
    tgt = np.zeros(n_out)
    pos = 0
    bounds = []
    for hz, d in notes:
        k = int(round(d * 1000 / FRAME))
        bounds.append((pos, min(n_out, pos + k), hz))
        pos += k
    for a, b, hz in bounds:
        tgt[a:b] = hz
    if pos < n_out:
        tgt[pos:] = bounds[-1][2]
    # glide between notes, then vibrato on held notes
    sm = tgt.copy()
    for i in range(1, n_out):
        sm[i] = sm[i - 1] + (tgt[i] - sm[i - 1]) * 0.35
    if vib:
        tt = np.arange(n_out) * FRAME / 1000
        for a, b, hz in bounds:
            seg = np.arange(a, b)
            age = (seg - a) * FRAME / 1000
            depth = np.clip((age - 0.18) / 0.25, 0, 1) * 0.022
            sm[a:b] *= 1 + depth * np.sin(2 * np.pi * 5.3 * tt[a:b])
    # fill short unvoiced gaps inside vowels so the line sounds legato
    f0o = np.where(v2, sm, 0.0)
    y = pw.synthesize(f0o, np.ascontiguousarray(sp2), np.ascontiguousarray(ap2), SR, FRAME)
    need = int(total * SR)
    y = y[:need] if len(y) >= need else np.pad(y, (0, need - len(y)))
    fade = min(len(y) // 4, int(0.02 * SR))
    if fade:
        y[:fade] *= np.linspace(0, 1, fade)
        y[-fade:] *= np.linspace(1, 0, fade)
    rms = np.sqrt(np.mean(y ** 2)) + 1e-9
    return y * (0.12 / rms)


# ---------------- backing ----------------
def tone(freq, dur, kind='tri', decay=3.0, vol=0.1):
    n = int(dur * SR)
    t = np.arange(n) / SR
    ph = 2 * np.pi * freq * t
    if kind == 'tri':
        w = 2 / np.pi * np.arcsin(np.sin(ph))
    elif kind == 'saw':
        w = 2 * ((freq * t) % 1) - 1
    else:
        w = np.sin(ph)
    env = np.exp(-decay * t) * np.minimum(1, t / 0.01)
    return w * env * vol


def add(buf, start, sig):
    i = int(start * SR)
    if i >= len(buf):
        return
    j = min(len(buf), i + len(sig))
    buf[i:j] += sig[: j - i]


CHORD_OF = {'C': 'C', 'E': 'C', 'G': 'C', 'F': 'F', 'A': 'F', 'D': 'G', 'B': 'G'}
CHORDS = {'C': ['C3', 'E3', 'G3'], 'F': ['F3', 'A3', 'C4'], 'G': ['G2', 'B2', 'D3']}


def hat(dur=0.05, vol=0.03):
    n = int(dur * SR)
    noise = np.random.uniform(-1, 1, n)
    noise = noise - np.convolve(noise, np.ones(4) / 4, mode='same')
    return noise * np.linspace(1, 0, n) * vol


def kick(vol=0.25):
    n = int(0.25 * SR)
    t = np.arange(n) / SR
    f = 140 * np.exp(-t * 12) + 50
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 14) * vol


def parse_tune_line(l):
    out = []
    for tok in l.split(' '):
        i = tok.rfind(':')
        syl, nb = tok[:i], tok[i + 1:]
        n, _, b = nb.partition('/')
        out.append((syl, n, float(b) if b else 1.0))
    return out


def clean_word(s):
    return re.sub(r"[^A-Za-z']", '', s)


def make_rhyme(song, ven, vhi):
    lines = [parse_tune_line(l) for l in song['tune']]
    intro = 2 * BEAT
    gap = 1 * BEAT
    marks, line_spans = [], []
    t = intro
    plan = []  # (start, line, words)
    for li, toks in enumerate(lines):
        start = t
        k = 0
        words = []
        while k < len(toks):
            grp = [toks[k]]
            while grp[-1][0].endswith('-') and k + 1 < len(toks):
                k += 1
                grp.append(toks[k])
            words.append(grp)
            k += 1
        for wi, grp in enumerate(words):
            notes = [(note_hz(n), b * BEAT) for _, n, b in grp]
            plan.append((t, li, wi, grp, notes))
            for syl, n, b in grp:
                marks.append([li, len([m for m in marks if m[0] == li]), round(t * 1000)])
                t += b * BEAT
        line_spans.append([round(start * 1000), round(t * 1000)])
        t += gap
    total = t + 2 * BEAT
    vox = np.zeros(int(total * SR) + SR)
    back = np.zeros_like(vox)
    dev_lines = song.get('dev')
    for start, li, wi, grp, notes in plan:
        if dev_lines:
            devw = re.sub(r'[,।.!?]', '', dev_lines[li]).split()
            text = devw[wi] if wi < len(devw) else ''.join(s for s, _, _ in grp)
            a = vhi.say(text)
        else:
            text = clean_word(''.join(s.rstrip('-') for s, _, _ in grp))
            a = vhi.say_english_indian(text) if INDIAN else ven.say(text)
        if len(a) < 400:
            continue
        add(vox, start, sing_word(a, notes))
    # backing: chord every 2 beats from the melody note sounding there, beat + offbeat hats
    note_at = []
    for start, li, wi, grp, notes in plan:
        tt = start
        for syl, n, b in grp:
            note_at.append((tt, n))
            tt += b * BEAT
    beats = int(total / BEAT)
    for bi in range(beats):
        bt = bi * BEAT
        cur = [n for (tt, n) in note_at if tt <= bt + 1e-6]
        n = cur[-1] if cur else (note_at[0][1] if note_at else 'C4')
        if bi % 2 == 0:
            ch = CHORDS[CHORD_OF.get(n[0], 'C')]
            add(back, bt, tone(note_hz(ch[0]) / 2, BEAT * 2, 'sine', 2.0, 0.16))
            for c in ch:
                add(back, bt + 0.01, tone(note_hz(c), BEAT * 1.8, 'tri', 2.5, 0.035))
        add(back, bt, kick(0.12 if bi % 2 else 0.2))
        add(back, bt + BEAT / 2, hat())
    mix = vox * 1.0 + back * 0.8
    return mix, {'marks': marks, 'lines': line_spans}


# ---------------- slokas ----------------
VOWEL_SIGNS = set('ािीुूृॄेैोौॢॣ')
LONG_SIGNS = set('ाीूेैोौ')
INDEP_V = set('अआइईउऊऋॠऌएऐओऔ')
LONG_INDEP = set('आईऊएऐओऔ')
VIRAMA = '्'


def aksharas(word):
    """Split a Devanagari word into syllable units, marking long ones."""
    out = []
    chars = list(word)
    i = 0
    while i < len(chars):
        c = chars[i]
        if c in INDEP_V:
            unit = c
            long = c in LONG_INDEP
            i += 1
        elif 'क' <= c <= 'ह' or c in 'क़ख़ग़ज़ड़ढ़फ़य़':
            unit = c
            i += 1
            long = False
            while i < len(chars) and chars[i] == VIRAMA and i + 1 < len(chars) and 'क' <= chars[i + 1] <= 'ह':
                unit += chars[i] + chars[i + 1]
                i += 2
            if i < len(chars) and chars[i] == VIRAMA:
                if out:
                    out[-1] = (out[-1][0] + unit + VIRAMA, True)
                    i += 1
                    continue
                unit += VIRAMA
                i += 1
            if i < len(chars) and chars[i] in VOWEL_SIGNS:
                long = chars[i] in LONG_SIGNS
                unit += chars[i]
                i += 1
        elif c == 'ॐ':
            out.append((c, True))
            i += 1
            continue
        else:
            if out:
                out[-1] = (out[-1][0] + c, out[-1][1] or c in 'ंःँ')
            i += 1
            continue
        while i < len(chars) and chars[i] in 'ंःँ':
            unit += chars[i]
            long = True
            i += 1
        # a following conjunct makes this syllable heavy
        if i + 1 < len(chars) and chars[i + 1] == VIRAMA:
            long = True
        out.append((unit, long))
    return out or [(word, False)]


SA = 'D4'
SCALE = {'Ni_': 'C#4', 'Sa': 'D4', 'Re': 'E4', 'Ga': 'F#4', 'Ma': 'G4', 'Pa': 'A4'}


def chant_notes(units, last_word, word_pos):
    """Simple traditional-style chant: mostly Sa-Re-Ga, rising on long syllables, falling at the end of a line."""
    notes = []
    n = len(units)
    for k, (u, long) in enumerate(units):
        d = CHANT_BEAT * (2 if long else 1)
        if last_word and k == n - 1:
            notes.append((note_hz(SCALE['Sa']), CHANT_BEAT * 3))
        elif last_word and k == n - 2:
            notes.append((note_hz(SCALE['Re']), d))
        elif u == 'ॐ':
            notes.append((note_hz(SCALE['Sa']), CHANT_BEAT * 3))
        elif long:
            notes.append((note_hz(SCALE['Ga'] if (word_pos + k) % 2 == 0 else SCALE['Re']), d))
        else:
            notes.append((note_hz(SCALE['Re'] if (word_pos + k) % 3 == 1 else SCALE['Sa']), d))
    return notes


def make_sloka(sl, vhi):
    t = 1.5
    line_spans = []
    plan = []
    for li, line in enumerate(sl['lines']):
        start = t
        words = re.sub(r'[।॥|,.!?0-9०-९]', ' ', line).split()
        for wi, wd in enumerate(words):
            units = aksharas(wd)
            notes = chant_notes(units, wi == len(words) - 1, wi)
            plan.append((t, wd, notes))
            t += sum(d for _, d in notes)
        line_spans.append([round(start * 1000), round(t * 1000)])
        t += CHANT_BEAT * 1.5
    total = t + 2.0
    vox = np.zeros(int(total * SR) + SR)
    back = np.zeros_like(vox)
    for start, wd, notes in plan:
        a = vhi.say(wd)
        if len(a) < 400:
            continue
        add(vox, start, sing_word(a, notes, vib=False))
    # tanpura-style drone: Pa, Sa, Sa, low Sa plucked in a cycle
    cyc = [SCALE['Pa'].replace('4', '3'), 'D4', 'D4', 'D3']
    tt, k = 0.0, 0
    while tt < total:
        f = note_hz(cyc[k % 4])
        add(back, tt, tone(f, 2.4, 'saw', 1.2, 0.02) + tone(f * 2, 2.4, 'sine', 1.4, 0.015))
        tt += 0.7
        k += 1
    # temple bell at the start
    for f, v in ((1320, .05), (1980, .03), (2640, .02)):
        add(back, 0.05, tone(f, 2.5, 'sine', 1.6, v))
    mix = vox + back * 0.9
    return mix, {'lines': line_spans}


def save_mp3(mix, path):
    peak = np.max(np.abs(mix)) + 1e-9
    mix = np.clip(mix / peak * 0.89, -1, 1)
    pcm = (mix * 32767).astype(np.int16).tobytes()
    subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-f', 's16le', '-ar', str(SR), '-ac', '1', '-i', '-',
                    '-codec:a', 'libmp3lame', '-b:a', '64k', path], input=pcm, check=True)


def main():
    en_path, hi_path = sys.argv[1], sys.argv[2]
    data = json.load(open(os.path.join(ROOT, 'tools', 'songs.json'), encoding='utf-8'))
    ven = Voice(en_path, 1.0)
    print('Indian English:', INDIAN, ' sample:', indian_phonemes('twinkle little star', set(Voice(hi_path).v.config.phoneme_id_map)))
    vhi = Voice(hi_path, 1.0)
    os.makedirs(OUT, exist_ok=True)
    index = {}
    only = set(sys.argv[3:])
    for r in data['rhymes']:
        if only and slug(r['t']) not in only:
            continue
        mix, meta = make_rhyme(r, ven, vhi)
        f = slug(r['t']) + '.mp3'
        save_mp3(mix, os.path.join(OUT, f))
        index[r['t']] = dict(meta, file='songs/' + f, kind='rhyme')
        print('rhyme', r['t'], round(len(mix) / SR, 1), 's')
    for s in data['slokas']:
        if only and slug(s['t']) not in only:
            continue
        mix, meta = make_sloka(s, vhi)
        f = slug(s['t']) + '.mp3'
        save_mp3(mix, os.path.join(OUT, f))
        index[s['t']] = dict(meta, file='songs/' + f, kind='sloka')
        print('sloka', s['t'], round(len(mix) / SR, 1), 's')
    old = {}
    ip = os.path.join(OUT, 'index.json')
    if only and os.path.exists(ip):
        old = json.load(open(ip, encoding='utf-8'))
    old.update(index)
    json.dump(old, open(ip, 'w', encoding='utf-8'), ensure_ascii=False)


if __name__ == '__main__':
    main()
