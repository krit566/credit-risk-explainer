"""Draw Penny, the piggy bank who guides both sites, once for each mood.

Run it again after changing the drawing:  python scripts/make_mascot.py
The animation lives inside each SVG, so an ordinary <img> tag is enough to show her moving.
"""
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "web" / "public" / "penny"
DARK, BODY, LIGHT, PINK, COIN = "#5E3A5C", "#C98BC9", "#E8C3E8", "#F4A9BE", "#F5C542"

EYES = '<g class="eyes"><circle cx="78" cy="98" r="7"/><circle cx="122" cy="98" r="7"/><g fill="#fff"><circle cx="80.500" cy="95.500" r="2.400"/><circle cx="124.500" cy="95.500" r="2.400"/></g></g>'
UP = '<g class="eyes"><circle cx="78" cy="98" r="8" fill="#fff"/><circle cx="122" cy="98" r="8" fill="#fff"/><circle cx="81" cy="94" r="4.500"/><circle cx="125" cy="94" r="4.500"/></g>'
HAPPY = '<path d="M69 100q9-12 18 0M113 100q9-12 18 0" class="line"/>'
SMILE = '<path d="M88 137q12 11 24 0" class="line"/>'
OPEN = '<path class="talk" d="M88 136h24q-2 15-12 15t-12-15z"/>'
LEFT = '<ellipse cx="42" cy="136" rx="10" ry="16" transform="rotate(25 42 136)" class="skin"/>'
RIGHT = '<ellipse cx="158" cy="136" rx="10" ry="16" transform="rotate(-25 158 136)" class="skin"/>'
RAISED = '<g class="wave"><ellipse cx="166" cy="100" rx="10" ry="19" transform="rotate(28 166 100)" class="skin"/></g>'
SPARKS = "".join(f'<path class="spark" style="animation-delay:{d}s" d="M{x} {y}l3 7 7 3-7 3-3 7-3-7-7-3 7-3z"/>'
                 for x, y, d in ((24, 40, 0), (176, 34, .3), (18, 96, .6), (184, 150, .45)))

MOODS = {                       # mood: (eyes, mouth, arms and extras, how the body moves)
    "hello": (EYES, OPEN, LEFT + RAISED, "bob"),
    "talk": (EYES, OPEN, LEFT + RIGHT, "bob"),
    "think": (UP, '<path d="M92 141h16" class="line"/>', LEFT + '<ellipse cx="136" cy="143" rx="9" ry="17" transform="rotate(48 136 143)" class="skin"/>'
              + "".join(f'<circle class="dot" style="animation-delay:{i * .3}s" cx="{160 + 11 * i}" cy="{50 - 12 * i}" r="{4 + 1.5 * i}"/>' for i in range(3)), "tilt"),
    "cheer": (HAPPY, OPEN, '<g class="wave"><ellipse cx="34" cy="96" rx="10" ry="19" transform="rotate(-28 34 96)" class="skin"/></g>' + RAISED + SPARKS, "jump"),
    "oops": (EYES + '<path d="M68 84l16-5M132 84l-16-5" class="line"/>', '<path d="M89 143q11-9 22 0" class="line"/>',
             LEFT + RIGHT + '<path class="sweat" d="M148 66q9 12 0 17q-9-5 0-17z"/>', "shake"),
}

STYLE = f"""
.skin{{fill:{BODY};stroke:{DARK};stroke-width:4}} .line{{fill:none;stroke:{DARK};stroke-width:4;stroke-linecap:round}}
.eyes{{fill:{DARK};transform-origin:100px 98px;animation:blink 4s infinite}} .talk{{fill:{DARK};transform-origin:100px 136px;animation:talk .45s 7 alternate}}
.wave{{transform-origin:150px 125px;animation:wave .6s infinite alternate ease-in-out}} .dot{{fill:{LIGHT};stroke:{DARK};stroke-width:2;animation:fade 1.2s infinite alternate}}
.spark{{fill:{COIN};animation:fade .6s infinite alternate}} .sweat{{fill:#8CC8EE;stroke:{DARK};stroke-width:2;animation:drip 1.4s infinite}}
.coin{{animation:coin 5s infinite}} .all{{transform-origin:100px 180px}}
.bob{{animation:bob 2.4s infinite ease-in-out}} .tilt{{animation:tilt 3s infinite ease-in-out}} .jump{{animation:jump .7s infinite ease-out}} .shake{{animation:shake .4s 4}}
@keyframes blink{{0%,94%,100%{{transform:scaleY(1)}}97%{{transform:scaleY(.1)}}}} @keyframes talk{{from{{transform:scaleY(.35)}}to{{transform:scaleY(1)}}}}
@keyframes wave{{from{{transform:rotate(-8deg)}}to{{transform:rotate(22deg)}}}} @keyframes fade{{from{{opacity:.15}}to{{opacity:1}}}}
@keyframes drip{{from{{transform:translateY(-4px);opacity:1}}to{{transform:translateY(16px);opacity:0}}}}
@keyframes coin{{0%,60%{{transform:translateY(-46px);opacity:0}}66%{{opacity:1}}80%,100%{{transform:translateY(22px);opacity:1}}}}
@keyframes bob{{50%{{transform:translateY(-5px) scale(1.015,.985)}}}} @keyframes tilt{{50%{{transform:rotate(5deg)}}}}
@keyframes jump{{0%,100%{{transform:scale(1.05,.94)}}50%{{transform:translateY(-14px) scale(.97,1.03)}}}} @keyframes shake{{25%{{transform:translateX(-5px)}}75%{{transform:translateX(5px)}}}}
@media (prefers-reduced-motion:reduce){{*{{animation:none!important}}}}
"""


def draw(eyes: str, mouth: str, extras: str, move: str) -> str:
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200"><style>{STYLE}</style>
<defs><clipPath id="slot"><rect x="60" y="0" width="80" height="50"/></clipPath></defs>
<ellipse cx="100" cy="186" rx="52" ry="7" fill="{DARK}" opacity=".15"/>
<g class="all {move}">
<g clip-path="url(#slot)"><g class="coin"><circle cx="100" cy="36" r="13" fill="{COIN}" stroke="{DARK}" stroke-width="3"/><path d="M100 29v14" class="line"/></g></g>
<g class="skin"><rect x="62" y="160" width="22" height="24" rx="8"/><rect x="116" y="160" width="22" height="24" rx="8"/></g>
<path d="M52 72Q36 38 50 34q18 0 32 20zM148 72q16-34 2-38q-18 0-32 20z" class="skin" stroke-linejoin="round"/>
<ellipse cx="100" cy="114" rx="62" ry="58" class="skin"/><ellipse cx="82" cy="78" rx="20" ry="9" fill="{LIGHT}" opacity=".7" transform="rotate(-24 82 78)"/>
<rect x="82" y="58" width="36" height="6" rx="3" fill="{DARK}"/>
<circle cx="60" cy="118" r="9" fill="{PINK}"/><circle cx="140" cy="118" r="9" fill="{PINK}"/>
{eyes}<ellipse cx="100" cy="117" rx="19" ry="13" fill="{LIGHT}" stroke="{DARK}" stroke-width="4"/><g fill="{DARK}"><ellipse cx="93" cy="117" rx="3" ry="4.500"/><ellipse cx="107" cy="117" rx="3" ry="4.500"/></g>
{mouth}{extras}</g></svg>
"""


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for mood, parts in MOODS.items():
        (OUT / f"{mood}.svg").write_text(draw(*parts), encoding="utf8", newline="\n")
    print("Drew", ", ".join(MOODS))
