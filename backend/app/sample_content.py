"""The demo library: made-up, neutral sample saves for screenshots and first-run exploring (see app.sample).

All creators and handles are fictional. Order matters: the first six read as "just understood" on Today.
Item = (kind, handle, topic, title, summary, tags, portrait, likes, points, features)
Point = (text, importance, kind, recall question, answer, try-it)
"""


def P(text, importance="core", kind="fact", q=None, a=None, try_it=None):
    return (text, importance, kind, q, a, try_it)


TOPICS = {
    "Content Creation": "Hooks, formats and what makes people stop scrolling.",
    "Video Editing": "Cuts, transitions, pacing and the craft of short video.",
    "AI & Dev Tools": "Building faster with AI, code and good tooling.",
    "Startups": "Finding users, pricing and shipping small products.",
    "Productivity": "Focus, habits and getting the right work done.",
    "Design": "Interfaces, colour, type and visual craft.",
    "Science": "How the world works, explained simply.",
    "Health": "Training, sleep and everyday energy.",
    "Money": "Saving, compounding and money basics.",
    "Cooking": "Techniques and the science of food.",
}

HOOK_CRAFT = {
    "pacing": "fast", "difficulty": "beginner", "cuts_per_min": 41.0,
    "style_tags": ["pattern interrupt", "text-on-screen hook", "jump cuts"],
    "how_its_made": "Opens mid-sentence on a tight close-up with the hook burned in as large on-screen text. "
                    "Jump cuts remove every pause, and a zoom punch-in lands on each key word.",
    "techniques": [
        {"name": "Cold open mid-sentence", "category": "structure", "confidence": "high", "start_s": 0.0,
         "how_to": "Cut the first breath and greeting; start on the most surprising word.",
         "evidence": "First frame already has speech in progress."},
        {"name": "Hook as large on-screen text", "category": "text", "confidence": "high", "start_s": 0.2,
         "how_to": "Put the promise on screen in 6 words or fewer, centred in the safe zone.",
         "evidence": "Bold caption covers the top third for 2.5 s."},
        {"name": "Punch-in zoom on key words", "category": "editing", "confidence": "high", "start_s": 1.4,
         "how_to": "Scale 100% → 115% on the beat of each emphasised word.", "evidence": "Framing jumps tighter on stressed words."},
        {"name": "Open loop teased at 3 s", "category": "structure", "confidence": "medium", "start_s": 3.0,
         "how_to": "Name the payoff but hold it until the end: \"the third one surprised me\".",
         "evidence": "Line promises a reveal that lands at the end."},
    ]}

JCUT_CRAFT = {
    "pacing": "fast", "difficulty": "beginner", "cuts_per_min": 34.0,
    "style_tags": ["split edits", "timeline screen recording", "before/after"],
    "how_its_made": "A screen recording of an editing timeline alternates with before and after playback. "
                    "Audio waveforms are highlighted as they slide under the cut, and each idea gets a bold title card.",
    "techniques": [
        {"name": "Split-edit demo on the timeline", "category": "editing", "confidence": "high", "start_s": 3.0,
         "how_to": "Unlink audio and video, then drag the audio edge left (J) or right (L) of the picture cut.",
         "evidence": "Timeline shows audio offset from video cuts."},
        {"name": "A/B before-and-after playback", "category": "structure", "confidence": "high", "start_s": 11.5,
         "how_to": "Play the hard cut, then the same moment with the split edit, labelled A and B.",
         "evidence": "On-screen labels BEFORE and AFTER."},
        {"name": "Kinetic title cards", "category": "text", "confidence": "high", "start_s": 0.4,
         "how_to": "Animate each word in with a 4-frame scale pop.", "evidence": "Title card at each section."},
        {"name": "Waveform highlight overlay", "category": "graphics", "confidence": "medium", "start_s": 7.2,
         "how_to": "Mask a coloured glow over the audio clip as it moves.", "evidence": "Glow follows the audio clip."},
    ]}

WHIP_CRAFT = {
    "pacing": "very fast", "difficulty": "intermediate", "cuts_per_min": 52.0,
    "style_tags": ["speed ramping", "whip pans", "sound design"],
    "how_its_made": "Two handheld clips filmed with matching fast pans are joined at peak motion. Speed ramps up "
                    "into the cut and down out of it, with directional blur and a whoosh on the cut frame.",
    "techniques": [
        {"name": "Speed ramp into and out of the cut", "category": "editing", "confidence": "high", "start_s": 4.1,
         "how_to": "Time-remap 100% → 400% over the last 8 frames, then 400% → 100% after the cut.",
         "evidence": "Motion accelerates sharply around the cut."},
        {"name": "Matched-direction whip pan", "category": "camera", "confidence": "high", "start_s": 4.3,
         "how_to": "End clip A and start clip B with a fast pan in the same direction.", "evidence": "Both clips pan right."},
        {"name": "Whoosh on the cut frame", "category": "sound", "confidence": "high", "start_s": 4.2,
         "how_to": "Place a whoosh so its peak lands exactly on the cut.", "evidence": "Audible whoosh at the transition."},
        {"name": "Directional motion blur", "category": "effects", "confidence": "medium", "start_s": 4.4,
         "how_to": "Add a horizontal blur that peaks on the cut frame.", "evidence": "Horizontal smear at the transition."},
    ]}

ITEMS = [
    ("instagram", "hookdoctor.edits", "Content Creation", "The 3-second hook formula behind most viral reels",
     "A short-form editor breaks the first three seconds into three beats: a pattern interrupt, a specific promise "
     "on screen, and an open loop that is only paid off at the end.",
     ["hooks", "retention", "short-form video"], True, 241000, [
         P("Viewers decide in about three seconds; spend them on a surprise, a specific promise and an open loop.", "core",
           "principle", "What three beats make up a strong 3-second hook?",
           "A pattern interrupt, a specific on-screen promise, and an open loop."),
         P("Cut the greeting and first breath. Start mid-sentence on the most surprising word.", "core", "tactic",
           "What should the very first frame of a reel contain?", "Speech already in progress, on the most surprising word.",
           "Re-cut your last video so it starts on its most surprising sentence."),
         P("Put the promise on screen in six words or fewer; most people watch with the sound off.", "supporting", "tactic"),
         P("Pay off the open loop in the last seconds so people watch to the end and replay.", "supporting", "principle"),
     ], {"craft": HOOK_CRAFT, "hook": "Your first three seconds are doing the wrong job.", "format": "talking head",
         "entities": []}),
    ("youtube", "shipit.weekends", "AI & Dev Tools", "I shipped an app in a weekend with an AI pair programmer",
     "A developer walks through their workflow: write a one-page spec first, have the AI write tests before code, "
     "commit in small steps, and review every diff like a teammate's pull request.",
     ["ai coding", "workflow", "side projects"], False, 38400, [
         P("Write a one-page spec before any code; the AI is only as clear as the brief.", "core", "tactic",
           "What should you write before asking an AI to build anything?", "A one-page spec of what it should do.",
           "Write a one-page spec for your next side project before opening the editor."),
         P("Ask for tests first, then the code that makes them pass. Tests are the guardrails.", "core", "tactic",
           "Why ask an AI for tests before code?", "Tests define done and catch regressions as it iterates."),
         P("Commit after every working step so a bad suggestion is one revert away.", "supporting", "tactic"),
     ], {"entities": []}),
    ("reddit", "r/startups", "Startups", "Our first 100 users came from one Reddit comment",
     "A founder shares the exact comment: answer the question fully first, mention the product last, and only "
     "where it genuinely solves the asker's problem. Replies explain why help beats pitch.",
     ["first users", "community marketing", "distribution"], False, None, [
         P("Answer the question completely before mentioning your product, and mention it last.", "core", "tactic",
           "How should you mention your product in a community thread?", "Only after fully answering the question, at the end.",
           "Find three questions your product solves and answer them without a link."),
         P("Help that stands on its own earns trust; a pitch disguised as help gets downvoted.", "core", "principle",
           "Why does help beat a pitch in community marketing?", "Standalone help earns trust; disguised pitches get removed."),
     ], {}),
    ("web", "fieldguide.example", "Science", "Octopuses have three hearts, and one stops when they swim",
     "Two hearts pump blood through the gills and a third through the body. The body heart pauses while swimming, "
     "which is why octopuses tire fast and prefer to crawl.",
     ["octopus", "marine biology", "evolution"], False, None, [
         P("Two hearts serve the gills; the third pumps blood to the rest of the body.", "core", "fact",
           "Why does an octopus have three hearts?", "Two pump blood through the gills and one through the body."),
         P("The body heart stops while the octopus swims, so swimming exhausts it.", "core", "fact",
           "Why do octopuses prefer crawling to swimming?", "Their body heart stops while swimming, so it tires them fast."),
         P("Their blood is blue: it carries oxygen with copper-based haemocyanin, not iron.", "supporting", "fact"),
     ], {}),
    ("instagram", "motionlab.edit", "Video Editing", "One whip-pan transition that makes any clip look expensive",
     "An editor joins two clips with a fast camera whip, ramping speed up into the cut and down after it, with a "
     "whoosh and directional blur to sell the motion.",
     ["speed ramp", "whip pan", "transitions"], True, 112000, [
         P("Ramp speed up at the end of clip A and down at the start of clip B so the cut hides in the blur.", "core", "tactic",
           "Where does the cut hide in a whip-pan transition?", "In the fastest, blurriest frames between the two ramps.",
           "Film two clips that end and start with a fast pan right, and join them with a ramp."),
         P("Both clips must whip in the same direction or the illusion breaks.", "core", "principle",
           "What must match between clips in a whip-pan transition?", "The direction of the camera whip."),
         P("A short whoosh does half the work of selling the motion.", "supporting", "tactic"),
     ], {"craft": WHIP_CRAFT, "hook": "One transition that makes any travel clip look expensive.", "format": "tutorial",
         "entities": []}),
    ("x", "promptsmith", "AI & Dev Tools", "Stop writing prompts. Write briefs.",
     "A thread arguing the best AI results come from treating the model like a smart new colleague: give context, "
     "the goal, an example of good output, and the exact format you want back.",
     ["prompting", "llms", "writing"], False, 12800, [
         P("Give the model what you'd give a new colleague: context, the goal, and what good looks like.", "core", "principle",
           "What does a good AI brief include?", "Context, the goal, an example of good output, and the format."),
         P("One worked example of the output you want beats a paragraph of adjectives.", "core", "tactic",
           "What beats a long description of the output you want?", "One concrete example of it.",
           "Add one example output to the prompt you use most."),
     ], {}),
    ("hn", "news.ycombinator.com", "AI & Dev Tools", "Show HN: You probably don't need a queue. Postgres can do it",
     "A write-up on using Postgres as a job queue with SELECT … FOR UPDATE SKIP LOCKED. Commenters compare it to "
     "Redis and Kafka and agree it covers most apps until thousands of jobs a second.",
     ["postgres", "job queue", "architecture"], False, None, [
         P("SELECT … FOR UPDATE SKIP LOCKED lets many workers pull jobs from one table without clashing.", "core", "fact",
           "Which Postgres clause makes a table work as a job queue?", "SELECT … FOR UPDATE SKIP LOCKED."),
         P("One fewer moving part beats theoretical scale you may never need.", "core", "principle",
           "Why use Postgres as a queue before adding Redis or Kafka?", "Fewer moving parts; it scales far enough for most apps."),
     ], {}),
    ("instagram", "cutroom.studio", "Video Editing", "J-cuts: the invisible edit pros use in every interview",
     "An editor shows how starting the next shot's audio before its picture (J-cut), or letting audio run past the "
     "cut (L-cut), hides edits and makes conversations flow.",
     ["j-cut", "l-cut", "sound design"], True, 87400, [
         P("In a J-cut the next shot's audio starts before its picture, pulling the viewer forward.", "core", "fact",
           "What is a J-cut?", "The next shot's audio starts before its picture appears."),
         P("In an L-cut the audio carries on after the picture cuts away.", "core", "fact",
           "What is an L-cut?", "Audio from the previous shot continues after the picture cuts."),
         P("Overlap dialogue by 6 to 12 frames on interview cuts and the edits disappear.", "supporting", "tactic",
           try_it="Re-cut one talking-head clip with 8-frame audio overlaps on every edit."),
     ], {"craft": JCUT_CRAFT, "hook": "Your cuts feel choppy because the sound cuts with the picture.",
         "format": "tutorial", "entities": []}),
    ("hn", "news.ycombinator.com", "Startups", "Show HN: I replaced a $40/month SaaS stack with one SQLite file",
     "A solo developer moved analytics, forms and a mailing list into one SQLite-backed app. The thread weighs "
     "the savings against backups, concurrency and the cost of their own time.",
     ["sqlite", "indie hacking", "costs"], False, None, [
         P("For a single-server app, SQLite handles far more traffic than most side projects ever see.", "core", "fact",
           "Why is SQLite enough for most side projects?", "On one server it handles far more traffic than they get."),
         P("Count your own maintenance hours before cancelling a tool to save money.", "supporting", "principle"),
     ], {}),
    ("youtube", "tinyphysics", "Science", "Why the sky is blue (and sunsets aren't) in 60 seconds",
     "Sunlight scatters off air molecules, and shorter wavelengths scatter far more. Blue spreads across the "
     "whole sky; at sunset light crosses more air, so only the reds get through.",
     ["light", "atmosphere", "physics"], True, 52900, [
         P("Scattering grows with the fourth power of frequency, so blue scatters about 5× more than red.", "core", "fact",
           "Why does blue light scatter more than red?", "Rayleigh scattering grows with frequency⁴."),
         P("Sunsets are red because light crosses much more air and the blue is scattered away first.", "core", "fact",
           "Why are sunsets red?", "Light travels through more air, so blue is scattered out and reds remain."),
     ], {}),
    ("web", "habitlab.example", "Productivity", "The 2-minute rule: why tiny habits beat big plans",
     "An essay on shrinking any new habit to a version that takes two minutes, like reading one page, so starting "
     "is effortless. Consistency comes first; the habit grows once it's automatic.",
     ["habits", "behaviour change", "consistency"], False, None, [
         P("Shrink a new habit to a two-minute version so starting takes no willpower.", "core", "tactic",
           "What is the 2-minute rule for habits?", "Scale the habit down until it takes two minutes to start.",
           "Pick one habit and define its two-minute version tonight."),
         P("Master showing up before optimising; a habit has to exist before it can improve.", "core", "principle",
           "Why focus on showing up before doing more?", "A habit must exist before it can be improved."),
     ], {}),
    ("x", "pixelpushers", "Design", "Dark mode isn't inverted colours: 4 rules designers miss",
     "A designer's thread: avoid pure black, show elevation by lightening surfaces, drop contrast slightly, and "
     "desaturate accent colours so they don't vibrate.",
     ["dark mode", "ui design", "colour"], False, 8700, [
         P("Show elevation in dark themes by making higher surfaces lighter, not by adding shadows.", "core", "principle",
           "How do dark themes show elevation?", "Higher surfaces get lighter instead of casting shadows."),
         P("Desaturate accents on dark backgrounds so they don't vibrate.", "core", "tactic",
           "Why desaturate accents in dark mode?", "Saturated colours vibrate against dark backgrounds."),
         P("Use a dark grey, not pure black, to keep depth and reduce smearing on OLED screens.", "supporting", "tactic"),
     ], {}),
    ("instagram", "steadystate.run", "Health", "Zone 2: the boring workout that adds years",
     "A coach explains Zone 2 as an easy pace where you can still talk in full sentences. It builds the aerobic "
     "base, and most endurance plans keep about 80% of training this easy.",
     ["zone 2", "cardio", "longevity"], True, 64100, [
         P("Zone 2 is a pace where you can still talk in full sentences.", "core", "fact",
           "What's a simple test for Zone 2 effort?", "You can still speak in full sentences."),
         P("Keep about 80% of training easy and 20% hard.", "core", "principle",
           "What is the 80/20 rule in endurance training?", "About 80% of training easy, 20% hard.",
           "Do three 40-minute Zone 2 sessions this week."),
     ], {}),
    ("instagram", "plain.money", "Money", "The rule of 72: napkin maths for compounding",
     "An animation stacks coins year by year to show returns on returns overtaking contributions. Divide 72 by "
     "the yearly rate to estimate how many years money takes to double.",
     ["compounding", "rule of 72", "saving"], True, 54700, [
         P("Divide 72 by the yearly rate to estimate how many years money takes to double.", "core", "principle",
           "How do you estimate how long money takes to double?", "Divide 72 by the yearly percentage rate."),
         P("Starting early beats starting big because growth compounds on itself.", "core", "principle",
           "Why does starting early matter so much with compounding?", "Returns earn returns, so time multiplies growth."),
     ], {}),
    ("reddit", "r/Cooking", "Cooking", "The pasta-water trick restaurant cooks swear by",
     "Cooks explain why they finish pasta in the pan with a splash of starchy cooking water: the starch "
     "emulsifies fat and water so the sauce clings instead of pooling.",
     ["pasta", "sauces", "kitchen science"], False, None, [
         P("Starchy pasta water emulsifies butter or oil with water so sauce clings to the pasta.", "core", "fact",
           "Why add pasta water to a sauce?", "Its starch emulsifies fat and water so the sauce clings."),
         P("Finish the pasta in the sauce for the last minute instead of pouring sauce on top.", "core", "tactic",
           "Where should pasta finish cooking?", "In the pan with the sauce, for the last minute.",
           "Save a mug of pasta water next time and finish the pasta in the pan."),
     ], {}),
    ("image", None, "AI & Dev Tools", "Screenshot: editor shortcuts that save an hour a week",
     "A cheat sheet: command palette, go to file, jump to symbol and multi-cursor. Learning these four removes "
     "most trips to the mouse.",
     ["keyboard shortcuts", "code editor", "workflow"], True, None, [
         P("Four shortcuts cover most mouse trips: command palette, go to file, jump to symbol, multi-cursor.", "core",
           "tactic", "Which four editor shortcuts remove most trips to the mouse?",
           "Command palette, go to file, jump to symbol, and multi-cursor.",
           "Use only the command palette for menu actions for one full day."),
         P("Multi-cursor editing turns a repetitive edit into a single action.", "supporting", "fact"),
     ], {"_screenshot": ["Shortcuts that pay rent", "", "Command palette   Cmd Shift P", "Go to file        Cmd P",
                         "Jump to symbol    Cmd Shift O", "Next match        Cmd D", "Cursor below      Cmd Opt Down",
                         "Toggle terminal   Ctrl `"]}),
    ("video", None, "Design", "Screen recording: 3 edits that fix almost any phone photo",
     "A screen recording of a phone photo editor: straighten the horizon, lift the shadows, then pull down the "
     "highlights. Small ordered tweaks beat any filter.",
     ["photo editing", "mobile", "exposure"], True, None, [
         P("Edit in order: straighten and crop, then shadows, then highlights.", "core", "tactic",
           "In what order should you make basic photo edits?", "Straighten and crop, then shadows, then highlights.",
           "Edit three old photos using only crop, shadows and highlights."),
         P("Lifting shadows recovers detail a filter would crush.", "supporting", "principle"),
     ], {}),
    ("youtube", "gears.explained", "Science", "How a mechanical watch keeps time with zero electronics",
     "A wound mainspring releases energy through a gear train. The escapement lets it out in tiny, even steps, "
     "and a balance wheel swinging back and forth sets the beat.",
     ["mechanisms", "horology", "engineering"], False, 31800, [
         P("The escapement releases the mainspring's energy in small, regular steps.", "core", "fact",
           "What does a watch's escapement do?", "It releases the mainspring's energy in small, regular steps."),
         P("The balance wheel's steady swing is what actually keeps time.", "core", "fact",
           "Which part of a mechanical watch sets the beat?", "The oscillating balance wheel."),
     ], {}),
    ("note", None, "Video Editing", "How do editors make cuts feel invisible?",
     "A saved answer from Ask: split edits let sound lead the picture, and matched whip pans with speed ramps hide "
     "the cut in motion blur.",
     ["editing", "transitions"], False, None, [
         P("Viewers follow sound and motion, not the cut point, so hide cuts inside them.", "core", "principle",
           "What do viewers follow instead of the cut point?", "Sound and motion."),
     ], {}),
]

LINKS = [  # (title A, title B, why they connect)
    ("Our first 100 users came from one Reddit comment", "The 3-second hook formula behind most viral reels",
     "Both win attention by giving value first: the hook promises a payoff, the comment answers before it pitches."),
    ("One whip-pan transition that makes any clip look expensive", "J-cuts: the invisible edit pros use in every interview",
     "Both hide the cut with sound: the whoosh sells the whip the way overlapping dialogue hides a J-cut."),
    ("Zone 2: the boring workout that adds years", "The rule of 72: napkin maths for compounding",
     "Same idea in two domains: small, steady inputs compounding over years beat short, intense bursts."),
]

COLLECTED = {  # collection -> [(title, "user" filed | "ai" suggested)]
    "Content ideas": [("The 3-second hook formula behind most viral reels", "user"),
                      ("One whip-pan transition that makes any clip look expensive", "user"),
                      ("J-cuts: the invisible edit pros use in every interview", "ai")],
    "Projects": [("Show HN: I replaced a $40/month SaaS stack with one SQLite file", "user"),
                 ("Show HN: You probably don't need a queue. Postgres can do it", "ai"),
                 ("I shipped an app in a weekend with an AI pair programmer", "ai")],
    "Learn": [("Octopuses have three hearts, and one stops when they swim", "user"),
              ("How a mechanical watch keeps time with zero electronics", "user"),
              ("Why the sky is blue (and sunsets aren't) in 60 seconds", "ai")],
    "DIY": [("The pasta-water trick restaurant cooks swear by", "ai")],
}

CONVERSATIONS = [
    ("What's the fastest way to get my first users?", [
        "Our first 100 users came from one Reddit comment", "The 3-second hook formula behind most viral reels"],
     "Two of your saves point the same way: **lead with value, pitch last.**\n\n"
     "- **Answer first, mention the product last.** One founder got their first 100 users from a single Reddit "
     "comment that fully solved the asker's problem and only then mentioned the product [1].\n"
     "- **Earn the first three seconds.** If you post video, open on a surprise and a specific promise, then pay it "
     "off at the end so people watch through [2].\n\n"
     "Try this week: find three questions your product solves and answer them without a link."),
    ("How do editors make cuts feel invisible?", [
        "J-cuts: the invisible edit pros use in every interview", "One whip-pan transition that makes any clip look expensive"],
     "Both ideas in your saves lean on **sound and motion**:\n\n"
     "- **Split edits.** Start the next shot's audio before its picture (a J-cut) or let it run past the cut (an "
     "L-cut). Overlapping dialogue by 6–12 frames makes interview cuts disappear [1].\n"
     "- **Hide the cut in motion.** Whip both clips the same way, ramp speed into and out of the cut, and put a "
     "whoosh on the cut frame [2].\n\n"
     "Common thread: viewers follow sound and motion, not the cut point."),
]

DIGEST = ([
    "The 3-second hook formula behind most viral reels", "I shipped an app in a weekend with an AI pair programmer",
    "Octopuses have three hearts, and one stops when they swim", "The rule of 72: napkin maths for compounding"],
    "### Attention is earned in seconds\n- Open on a surprise, promise something specific, and hold the payoff for "
    "the end [1].\n\n"
    "### Building with AI\n- Write the spec and the tests first; the AI fills in the middle [2].\n\n"
    "### Worth knowing\n- An octopus's body heart stops while it swims, which is why it would rather crawl [3].\n"
    "- Divide 72 by the yearly rate to see how long money takes to double [4].")

SYNTHESES = {
    "Video Editing": ([
        "J-cuts: the invisible edit pros use in every interview", "One whip-pan transition that makes any clip look expensive"],
        "- Sound leads the picture: J-cuts and L-cuts hide edits inside a conversation [1].\n"
        "- Motion hides cuts too: matched whip pans plus speed ramps put the edit in the blur [2]."),
    "AI & Dev Tools": ([
        "I shipped an app in a weekend with an AI pair programmer", "Stop writing prompts. Write briefs.",
        "Show HN: You probably don't need a queue. Postgres can do it"],
        "- Brief the AI like a new colleague: context, goal, and one example of good output [2].\n"
        "- Spec and tests first, then small commits you can revert [1].\n"
        "- Prefer boring infrastructure: Postgres can be your queue until thousands of jobs a second [3]."),
}

PROFILE = """## Interests
- Short-form video craft: hooks, cuts, transitions and what keeps people watching (goes deep: stars most of these)
- Building with AI and boring, dependable tools (Postgres, SQLite)

## What they act on
- Concrete editing techniques they can copy, and "try this week" tactics about getting first users

## What they skip
- Not enough signal yet

## Goals and projects
- Seems to be shipping a small product and growing an audience with video

## Preferred takeaways
- Exact numbers and steps (frames, ratios, minutes) over general advice"""
