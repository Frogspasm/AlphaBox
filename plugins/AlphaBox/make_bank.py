"""Writes AlphaBox's factory bank Content/Banks/FROGSPASM.txt.

Slot 1 is the owner's own patch, kept exactly as saved on the MPC. Slots 2-64 are new patches written for AlphaBox (not
copied from any Alpha Juno bank), four pages of 16 on the BANKS page:

    001-016  leads          017-032  basses          033-048  pads, strings, brass, organ
    049-064  keys, plucks, bells, effects and drums

Each patch is the Init values plus its own changes. LEVELS holds each patch's volume, measured so that held sounds
play at about the same loudness (-17 dB RMS for one note, or the chord a pad is played with) and plucks and drums peak
at about -6 dB; a patch not in LEVELS keeps its own volume. Re-measure after changing a patch's sound.
Run:  python plugins/AlphaBox/make_bank.py
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "Content", "Banks", "FROGSPASM.txt")

# The Init values, in the plugin's parameter order (src/AlphaBox.cpp). Choice parameters are indices.
INIT = [
    ("volume", 75), ("range", 2), ("tune", 0), ("saw", 100), ("pulse", 0), ("sub", 0), ("noise", 0), ("pw", 0),
    ("pwmdepth", 0), ("pwmsrc", 0), ("subtype", 0), ("lfopitch", 0), ("envpitch", 0), ("bendrange", 2), ("porta", 0),
    ("cutoff", 70), ("res", 20), ("envamt", 30), ("lfovcf", 0), ("keyfollow", 50), ("hpf", 1), ("velvcf", 20),
    ("vcamode", 0), ("velvca", 40), ("t1", 5), ("l1", 100), ("t2", 300), ("l2", 70), ("t3", 600), ("l3", 60),
    ("t4", 300), ("envkey", 0), ("lforate", 5), ("lfodelay", 0), ("lfowave", 0), ("modwheel", 50), ("chorus", 1),
    ("chorusrate", 0.6), ("chorusdepth", 60), ("pwmrate", 0), ("sawwave", 0), ("pulsewave", 2), ("subwave", 0),
    ("aftvib", 0), ("aftvcf", 0), ("aftvca", 0), ("keymode", 0), ("velpitch", 0), ("velenv", 0),
]
IDS = [k for k, _ in INIT]

# Choice names, for readability below.
R32, R16, R8, R4 = 0, 1, 2, 3                         # range
BOOST, FLAT, HP1, HP2 = 0, 1, 2, 3                    # hpf
ENV, GATE = 0, 1                                      # vcamode
POLY, MONO, LEGATO = 0, 1, 2                          # keymode
TRI, SQR, SAW, RND = 0, 1, 2, 3                       # lfowave
SAW1, SAWCOMB, SAWPWM, SAWCOMB3, SAWCOMB13 = 0, 1, 2, 3, 4          # sawwave
PSQ, PCOMB3, PPWM = 0, 1, 2                                         # pulsewave
SUB_SQ, SUB_COMB, SUB_25, SUB_COMB1, SUB2_SQ, SUB2_PULSE = range(6)  # subwave

# The owner's patch, as saved on the MPC (only the ids it was saved with; the rest take their Init values).
OWNER = ("What the_HOOVER_001",
         "volume=58.3465 range=0 tune=0 saw=100 pulse=100 sub=100 noise=25 pw=0 pwmdepth=100 pwmsrc=0 subtype=0 "
         "lfopitch=0 envpitch=12 bendrange=5 porta=0 cutoff=60.6299 res=0 envamt=59.0551 lfovcf=59.0551 "
         "keyfollow=69.2913 hpf=0 velvcf=50 vcamode=0 velvca=60 t1=25.3659 l1=53.5433 t2=56.2341 l2=100 t3=44.0003 "
         "l3=100 t4=790.02 envkey=56.6929 lforate=0.504152 lfodelay=1.51181 lfowave=0 modwheel=50 chorus=1 "
         "chorusrate=2.80529 chorusdepth=60 pwmrate=80.315 sawwave=2 pulsewave=2 subwave=5")

P = []   # (name, changes)
def p(name, **kw):
    assert len(name) <= 24, name
    for k in kw: assert k in IDS, (name, k)
    P.append((name, kw))

# Envelope shorthands: (t1, l1, t2, l2, t3, l3, t4) in ms and %.
def env(t1, l1, t2, l2, t3, l3, t4): return dict(t1=t1, l1=l1, t2=t2, l2=l2, t3=t3, l3=l3, t4=t4)
HOLD  = env(3, 100, 200, 100, 200, 100, 150)          # organ-like: straight to full and stay
LEAD  = env(4, 100, 250, 85, 600, 80, 220)

# ---------------------------------------------------------------- 002-016 leads
p("Classic Saw Lead", saw=100, sub=40, keymode=LEGATO, porta=0.06, cutoff=58, res=30, envamt=35, keyfollow=70,
  lfopitch=28, lfodelay=0.5, lforate=5.5, chorusdepth=40, aftvib=40, aftvcf=25, velenv=40, **LEAD)
p("Square Lead", saw=0, pulse=100, pulsewave=PSQ, keymode=MONO, cutoff=55, res=15, envamt=30, keyfollow=70,
  lfopitch=26, lfodelay=0.7, lforate=5.2, chorusdepth=30, aftvib=40, aftvcf=20, **LEAD)
p("Thin Pulse Glide", saw=0, pulse=100, pulsewave=PSQ, pw=72, keymode=LEGATO, porta=0.14, cutoff=66, res=25, envamt=20,
  keyfollow=60, lfopitch=24, lfodelay=0.9, chorus=0, aftvib=50, aftvcf=30, hpf=HP1, **LEAD)
p("Hollow Comb Lead", sawwave=SAWCOMB3, saw=100, keymode=MONO, cutoff=72, res=20, envamt=20, lfopitch=25,
  lfodelay=0.6, chorusdepth=45, aftvib=35, aftvca=25, **LEAD)
p("Rave Hoover", range=R16, sawwave=SAWPWM, saw=100, pulse=80, sub=70, subwave=SUB2_PULSE, pwmdepth=90, lforate=7,
  keymode=LEGATO, porta=0.12, vcamode=GATE, envpitch=-7, cutoff=80, res=10, envamt=0, velvca=10,
  t1=1, l1=100, t2=260, l2=0, t3=1, l3=0, t4=350, chorusrate=4.5, chorusdepth=100, bendrange=7)
p("Screaming Reso", saw=100, keymode=MONO, cutoff=38, res=75, envamt=45, keyfollow=60, lfopitch=26,
  lfodelay=0.4, chorusdepth=30, aftvcf=50, aftvib=30, velenv=50, **LEAD)
p("Breathy Flute", saw=0, pulse=60, pulsewave=PSQ, noise=18, keymode=MONO, cutoff=46, res=10, envamt=18, keyfollow=85,
  hpf=HP1, lfopitch=27, lfodelay=0.8, lforate=5, chorusdepth=35, aftvib=35, aftvca=30, velvca=60,
  t1=70, l1=100, t2=300, l2=80, t3=600, l3=75, t4=180)
p("Brass Solo", saw=100, keymode=MONO, cutoff=32, res=12, envamt=55, keyfollow=60, velenv=60, aftvcf=40, aftvib=25,
  lfopitch=24, lfodelay=0.8, chorusdepth=35, t1=50, l1=100, t2=300, l2=75, t3=800, l3=70, t4=200)
p("Glide Poly Saw", saw=100, sub=30, porta=0.22, cutoff=55, res=20, envamt=35, chorusdepth=70, aftvcf=25,
  t1=10, l1=100, t2=400, l2=70, t3=900, l3=65, t4=400)
p("Chip Octave Trill", range=R4, saw=0, pulse=100, pulsewave=PSQ, cutoff=100, res=0, envamt=0, keyfollow=0,
  vcamode=GATE, lfopitch=100, lfowave=SQR, lforate=12, chorus=0, velvca=20, keymode=MONO, **HOLD)
p("Wah Lead", saw=100, sub=30, keymode=MONO, cutoff=36, res=58, envamt=10, lfovcf=55, lforate=3, chorusdepth=40,
  aftvcf=40, **LEAD)
p("Mellow Sine", range=R4, saw=0, sub=100, subwave=SUB_SQ, cutoff=48, res=0, envamt=8, keyfollow=100,
  keymode=LEGATO, porta=0.08, lfopitch=26, lfodelay=0.6, chorusdepth=40, aftvib=40, aftvca=30,
  t1=25, l1=100, t2=300, l2=95, t3=500, l3=95, t4=300)
p("Env PWM Lead", saw=0, pulse=100, pulsewave=PPWM, pw=10, pwmdepth=70, pwmsrc=1, keymode=MONO, cutoff=50, res=55,
  envamt=35, lfopitch=24, lfodelay=0.6, chorusdepth=40, aftvcf=35, velenv=40,
  t1=3, l1=100, t2=700, l2=50, t3=1500, l3=45, t4=250)
p("Whammy Bend Lead", sawwave=SAWCOMB, saw=100, pulse=60, pulsewave=PCOMB3, keymode=LEGATO, bendrange=12, porta=0.04,
  cutoff=60, res=25, envamt=25, chorusdepth=50, aftvib=60, aftvcf=30, **LEAD)
p("Random Filter Lead", saw=100, sub=30, keymode=MONO, cutoff=42, res=68, envamt=15, lfovcf=45, lfowave=RND,
  lforate=8, chorusdepth=45, aftvcf=30, **LEAD)

# ---------------------------------------------------------------- 017-032 basses
BASS = dict(chorus=0, keymode=MONO, hpf=BOOST)
p("Punch Bass", range=R16, saw=100, sub=60, cutoff=24, res=25, envamt=50, velenv=40, velvca=50,
  t1=1, l1=100, t2=200, l2=45, t3=600, l3=40, t4=80, **BASS)
p("Pure Sub", range=R8, saw=0, sub=100, subwave=SUB_SQ, cutoff=40, res=0, envamt=5, keyfollow=100, vcamode=GATE,
  velvca=30, t1=2, l1=100, t2=100, l2=100, t3=100, l3=100, t4=60, chorus=0, keymode=LEGATO, hpf=BOOST)
p("Squelch Bass", range=R16, saw=100, cutoff=16, res=80, envamt=62, keyfollow=40, vcamode=GATE, velenv=70,
  aftvcf=40, porta=0.06, t1=1, l1=100, t2=260, l2=0, t3=1, l3=0, t4=40, chorus=0, keymode=LEGATO, hpf=FLAT)
p("Square Pick Bass", range=R16, saw=0, pulse=100, pulsewave=PSQ, pw=30, sub=40, cutoff=28, res=15, envamt=42,
  velenv=40, velvca=50, t1=1, l1=100, t2=180, l2=40, t3=900, l3=30, t4=70, **BASS)
p("Comb Bass", range=R16, sawwave=SAWCOMB13, saw=100, sub=50, cutoff=42, res=20, envamt=30, velenv=30,
  t1=1, l1=100, t2=250, l2=60, t3=700, l3=55, t4=90, **BASS)
p("Rubber Bass", range=R16, saw=60, pulse=60, pulsewave=PSQ, sub=40, vcamode=GATE, envpitch=3, cutoff=24, res=50,
  envamt=45, velenv=50, velpitch=60, t1=1, l1=100, t2=90, l2=0, t3=1, l3=0, t4=60, **BASS)
p("Wobble Bass", range=R16, saw=100, sub=70, cutoff=24, res=45, envamt=5, lfovcf=72, lforate=3, vcamode=GATE,
  modwheel=0, aftvcf=30, t1=2, l1=100, t2=100, l2=100, t3=100, l3=100, t4=80, chorus=0, keymode=LEGATO, hpf=BOOST)
p("Two Octave Sub", range=R8, saw=60, sub=100, subwave=SUB2_SQ, cutoff=26, res=10, envamt=25,
  t1=1, l1=100, t2=300, l2=70, t3=800, l3=65, t4=100, **BASS)
p("Fingered Bass", range=R16, saw=100, cutoff=32, res=10, envamt=45, velvcf=40, velvca=60, velenv=40,
  t1=2, l1=100, t2=300, l2=40, t3=1500, l3=0, t4=60, **BASS)
p("Pluck Bass", range=R16, saw=100, sub=50, cutoff=14, res=35, envamt=68, velenv=50,
  t1=1, l1=100, t2=120, l2=25, t3=600, l3=15, t4=60, **BASS)
p("Comb Slap", range=R16, saw=40, pulse=100, pulsewave=PCOMB3, pw=50, cutoff=32, res=25, envamt=50, velenv=60,
  velvca=60, t1=1, l1=100, t2=120, l2=35, t3=800, l3=20, t4=60, **BASS)
p("Growl Bass", range=R16, sawwave=SAWPWM, saw=100, pwmdepth=80, pwmsrc=1, sub=50, cutoff=28, res=40, envamt=40,
  lfovcf=15, lforate=5.5, aftvcf=40, t1=2, l1=100, t2=400, l2=60, t3=900, l3=55, t4=90, **BASS)
p("Glide Bass", range=R16, saw=0, pulse=100, pulsewave=PSQ, sub=80, cutoff=30, res=30, envamt=35, porta=0.18,
  t1=2, l1=100, t2=300, l2=70, t3=800, l3=65, t4=90, chorus=0, keymode=LEGATO, hpf=BOOST)
p("Fat 16ft Bass", range=R16, saw=100, pulse=100, pulsewave=PSQ, sub=100, cutoff=30, res=15, envamt=35,
  chorus=1, chorusdepth=35, t1=2, l1=100, t2=300, l2=70, t3=900, l3=65, t4=100, keymode=MONO, hpf=FLAT)
p("Backwards Bass", range=R16, saw=100, sub=50, cutoff=55, res=30, envamt=-45, t1=350, l1=100, t2=300, l2=80,
  t3=500, l3=75, t4=120, **BASS)
p("Organ Bass", range=R16, saw=0, pulse=100, pulsewave=PSQ, sub=100, vcamode=GATE, cutoff=34, res=10, envamt=30,
  t1=1, l1=100, t2=120, l2=0, t3=1, l3=0, t4=40, **BASS)

# ---------------------------------------------------------------- 033-048 pads, strings, brass, organ
PAD = env(800, 90, 1500, 100, 2000, 90, 2000)
p("Warm Pad", saw=100, sub=30, pwmdepth=40, lforate=0.8, cutoff=44, res=15, envamt=15, chorusrate=0.5,
  chorusdepth=80, lfopitch=16, aftvcf=25, aftvca=20, **PAD)
p("String Machine", saw=50, pulse=100, pwmdepth=60, lforate=5, hpf=HP1, cutoff=60, res=10, envamt=10,
  chorusrate=0.8, chorusdepth=90, lfopitch=18, lfodelay=0.8, aftvib=30, aftvca=25,
  t1=250, l1=100, t2=600, l2=95, t3=800, l3=95, t4=900)
p("Slow Strings", saw=0, pulse=100, pwmdepth=50, lforate=4.5, hpf=HP2, cutoff=58, res=5, envamt=12,
  chorusrate=0.5, chorusdepth=85, lfopitch=20, lfodelay=1.2, aftvib=30, aftvca=25,
  t1=1500, l1=100, t2=1500, l2=95, t3=1500, l3=95, t4=2200)
p("Hollow Choir", sawwave=SAWCOMB3, saw=60, pulse=100, pulsewave=PPWM, pwmdepth=30, cutoff=46, res=35, envamt=10, lfovcf=8,
  lforate=0.4, hpf=HP1, chorusrate=0.7, chorusdepth=100, lfopitch=18, aftvca=25,
  t1=600, l1=100, t2=1000, l2=90, t3=1200, l3=90, t4=1500)
p("Brass Section", saw=100, cutoff=30, res=10, envamt=55, keyfollow=60, velenv=60, aftvcf=40, chorusdepth=55,
  lfopitch=17, lfodelay=0.8, t1=70, l1=100, t2=300, l2=80, t3=900, l3=72, t4=250)
p("Soft Brass", saw=100, cutoff=28, res=8, envamt=45, keyfollow=60, velenv=50, aftvcf=35,
  chorusdepth=70, t1=220, l1=100, t2=500, l2=75, t3=1000, l3=70, t4=400)
p("Resonant Sweep Pad", saw=100, pulse=40, noise=8, cutoff=14, res=62, envamt=60, chorusdepth=70,
  t1=3000, l1=100, t2=4000, l2=40, t3=3000, l3=35, t4=2500)
p("Glass Pad", sawwave=SAWCOMB13, saw=100, pulse=50, pulsewave=PCOMB3, hpf=HP2, cutoff=78, res=10, envamt=5,
  chorusrate=1.2, chorusdepth=90, aftvca=25, t1=700, l1=100, t2=1000, l2=90, t3=1500, l3=85, t4=2500)
p("Dark Drone", range=R16, saw=100, sub=60, noise=10, cutoff=20, res=50, envamt=5, lfovcf=22, lforate=0.1,
  chorusrate=0.3, chorusdepth=90, t1=2000, l1=100, t2=2000, l2=100, t3=2000, l3=100, t4=4000)
p("PWM Pad", saw=0, pulse=100, pw=30, pwmdepth=80, pwmrate=30, cutoff=48, res=12, envamt=10, lfovcf=10,
  lforate=0.2, chorusdepth=75, aftvca=20, **PAD)
p("Shimmer Pad", range=R4, saw=0, pulse=100, pwmdepth=50, hpf=HP2, cutoff=70, res=15, envamt=10,
  chorusrate=2, chorusdepth=100, lfopitch=15, t1=1200, l1=100, t2=1500, l2=90, t3=2000, l3=85, t4=3000)
p("Combo Organ", vcamode=GATE, sawwave=SAWCOMB, saw=70, pulse=80, pulsewave=PCOMB3, cutoff=62, res=5, envamt=0,
  keyfollow=70, velvca=0, chorusrate=6, chorusdepth=60, **HOLD)
p("Perc Organ", vcamode=GATE, saw=0, pulse=100, pulsewave=PSQ, sub=60, cutoff=48, res=15, envamt=30, keyfollow=70,
  velvca=0, chorusrate=5.5, chorusdepth=50, t1=1, l1=100, t2=160, l2=0, t3=1, l3=0, t4=60)
p("Rising Pad", saw=100, pwmdepth=40, cutoff=18, res=30, envamt=55, chorusdepth=80,
  t1=5000, l1=100, t2=2000, l2=90, t3=2000, l3=90, t4=2500)
p("Vowel Pad", sawwave=SAWCOMB, saw=100, pulse=60, pulsewave=PCOMB3, cutoff=38, res=70, envamt=10, lfovcf=25,
  lforate=0.3, chorusdepth=85, aftvcf=25, t1=500, l1=100, t2=1000, l2=95, t3=1000, l3=95, t4=1500)
p("Space Strings", saw=100, pulse=80, pwmdepth=60, lforate=4, hpf=HP1, cutoff=54, res=10, envamt=10,
  chorusrate=0.35, chorusdepth=100, lfopitch=30, lfodelay=1.6, aftvib=25,
  t1=1200, l1=100, t2=1500, l2=90, t3=2000, l3=90, t4=3000)

# ---------------------------------------------------------------- 049-064 keys, plucks, bells, effects, drums
p("Electric Piano", saw=0, pulse=100, pulsewave=PSQ, sub=40, cutoff=38, res=5, envamt=35, velvcf=40, velvca=70,
  velenv=50, envkey=40, chorusrate=1.5, chorusdepth=60, t1=1, l1=100, t2=300, l2=50, t3=3000, l3=0, t4=400)
p("Clav Funk", saw=0, pulse=100, pulsewave=PSQ, pw=80, hpf=HP2, cutoff=48, res=30, envamt=40, velvcf=40, velvca=60,
  velenv=50, chorus=0, envkey=40, t1=1, l1=100, t2=120, l2=30, t3=600, l3=0, t4=60)
p("Harpsi Comb", sawwave=SAWCOMB3, saw=100, pulse=50, pulsewave=PSQ, pw=60, hpf=HP1, cutoff=62, res=10, envamt=25,
  envkey=50, velvca=40, chorusdepth=40, t1=1, l1=100, t2=200, l2=40, t3=1500, l3=0, t4=300)
p("Saw Pluck", saw=100, cutoff=24, res=40, envamt=65, velenv=60, velvca=50, envkey=40, chorusdepth=60,
  t1=1, l1=100, t2=150, l2=20, t3=800, l3=0, t4=250)
p("Soft Mallet", saw=0, pulse=80, pulsewave=PCOMB3, sub=50, hpf=HP1, cutoff=44, res=5, envamt=25, envkey=60,
  velvca=60, chorusdepth=50, t1=1, l1=100, t2=400, l2=0, t3=1, l3=0, t4=400)
p("Comb Bell", sawwave=SAWCOMB13, saw=100, pulse=60, pulsewave=PCOMB3, hpf=HP2, cutoff=84, res=0, envamt=0,
  envkey=40, velvca=50, chorusrate=1, chorusdepth=80, t1=1, l1=100, t2=2500, l2=30, t3=4000, l3=0, t4=2500)
p("Music Box", range=R4, saw=0, pulse=100, pulsewave=PSQ, pw=40, hpf=HP2, cutoff=74, res=0, envamt=10, envkey=50,
  velvca=50, chorusdepth=50, t1=1, l1=100, t2=900, l2=0, t3=1, l3=0, t4=900)
p("Steel Pluck", saw=100, pulse=40, cutoff=34, res=70, envamt=50, keyfollow=100, velenv=50, velvca=50, envkey=40,
  chorusdepth=40, t1=1, l1=100, t2=250, l2=20, t3=900, l3=0, t4=300)
p("Poly Stab", saw=100, cutoff=40, res=20, envamt=55, velenv=50, velvca=50, chorusdepth=80,
  t1=1, l1=100, t2=250, l2=20, t3=300, l3=0, t4=150)
p("Comb Chord Stab", sawwave=SAWCOMB, saw=100, pulse=70, pulsewave=PCOMB3, cutoff=52, res=30, envamt=40, velenv=40,
  velvca=50, chorusdepth=90, t1=1, l1=100, t2=350, l2=15, t3=400, l3=0, t4=200)
p("Laser Zap", range=R4, saw=100, vcamode=GATE, envpitch=12, velpitch=50, cutoff=40, res=70, envamt=60, chorus=0,
  velvca=30, t1=1, l1=100, t2=160, l2=0, t3=1, l3=0, t4=60)
p("Synth Tom", range=R16, saw=0, pulse=60, pulsewave=PSQ, sub=100, noise=10, envpitch=7, cutoff=40, res=20,
  envamt=40, velvca=70, velpitch=40, chorus=0, hpf=BOOST, t1=1, l1=100, t2=350, l2=0, t3=1, l3=0, t4=300)
p("Noise Snare", saw=0, pulse=70, pulsewave=PSQ, noise=100, envpitch=5, hpf=HP1, cutoff=85, res=10, envamt=10,
  velvca=70, chorus=0, t1=1, l1=100, t2=180, l2=0, t3=1, l3=0, t4=150)
p("Storm Drone", range=R32, saw=100, noise=100, cutoff=30, res=60, envamt=10, lfovcf=50, lforate=0.12, keyfollow=30,
  chorusdepth=80, t1=2000, l1=100, t2=2000, l2=100, t3=2000, l3=100, t4=3000)
p("Siren", range=R8, saw=100, lfopitch=100, lforate=0.4, cutoff=70, res=20, envamt=0,
  vcamode=GATE, chorusdepth=50, modwheel=0, **HOLD)
p("Computer Bleeps", saw=0, pulse=100, pulsewave=PSQ, lfopitch=85, lfowave=RND, lforate=9, cutoff=70, res=40,
  lfovcf=30, envamt=0, vcamode=GATE, chorus=0, **HOLD)

assert len(P) == 63, len(P)

# Volumes after levelling (patch name -> volume). Written by the levelling run; see the docstring.
LEVELS = {
    'Classic Saw Lead': 82,
    'Square Lead': 42,
    'Thin Pulse Glide': 74,
    'Hollow Comb Lead': 91,
    'Rave Hoover': 47,
    'Screaming Reso': 82,
    'Breathy Flute': 100,
    'Brass Solo': 83,
    'Glide Poly Saw': 97,
    'Chip Octave Trill': 39,
    'Wah Lead': 79,
    'Mellow Sine': 51,
    'Env PWM Lead': 74,
    'Whammy Bend Lead': 91,
    'Random Filter Lead': 74,
    'Punch Bass': 79,
    'Pure Sub': 38,
    'Squelch Bass': 42,
    'Square Pick Bass': 58,
    'Comb Bass': 84,
    'Rubber Bass': 100,
    'Wobble Bass': 39,
    'Two Octave Sub': 44,
    'Fingered Bass': 100,
    'Pluck Bass': 100,
    'Comb Slap': 100,
    'Growl Bass': 82,
    'Glide Bass': 36,
    'Fat 16ft Bass': 52,
    'Backwards Bass': 50,
    'Organ Bass': 27,
    'Warm Pad': 39,
    'String Machine': 47,
    'Slow Strings': 64,
    'Hollow Choir': 49,
    'Brass Section': 46,
    'Soft Brass': 51,
    'Resonant Sweep Pad': 54,
    'Glass Pad': 60,
    'Dark Drone': 37,
    'PWM Pad': 31,
    'Shimmer Pad': 44,
    'Combo Organ': 48,
    'Perc Organ': 38,
    'Rising Pad': 56,
    'Vowel Pad': 40,
    'Space Strings': 83,
    'Electric Piano': 47,
    'Clav Funk': 70,
    'Harpsi Comb': 86,
    'Saw Pluck': 72,
    'Soft Mallet': 92,
    'Comb Bell': 62,
    'Music Box': 56,
    'Steel Pluck': 100,
    'Poly Stab': 75,
    'Comb Chord Stab': 64,
    'Laser Zap': 100,
    'Synth Tom': 89,
    'Noise Snare': 100,
    'Storm Drone': 100,
    'Siren': 81,
    'Computer Bleeps': 52,
}

def fmt(x):
    return ("%g" % round(x, 4)) if isinstance(x, float) else str(x)

def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    lines = ['# AlphaBox bank "FROGSPASM": <slot>\\t<name>\\t<parameter id>=<value> ...']
    lines.append("001\t%s\t%s" % OWNER)
    for i, (name, kw) in enumerate(P):
        vals = dict(INIT); vals.update(kw)
        if name in LEVELS and not os.environ.get("NO_LEVELS"): vals["volume"] = LEVELS[name]
        lines.append("%03d\t%s\t%s" % (i + 2, name, " ".join("%s=%s" % (k, fmt(vals[k])) for k in IDS)))
    with open(OUT, "w", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    print("wrote", OUT, len(lines) - 1, "programs")

if __name__ == "__main__":
    main()
