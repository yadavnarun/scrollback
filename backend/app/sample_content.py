"""The demo library: made-up, neutral sample saves for screenshots and first-run exploring (see app.sample).

All creators and handles are fictional. Order matters: the first six read as "just understood" on Today.
Item = (kind, handle, topic, title, summary, tags, portrait, likes, points, features). Features starting with "_" are
seeding hints, not stored: `_screenshot` (lines of a generated screenshot), `_duration_s` (the video's length).
Point = (text, importance, kind, recall question, answer, try-it, at_s: where in the video it's said)
Thumbnails: PHOTOS maps titles to stock photos in app/sample_assets; the rest get generated artwork.
"""


def P(text, importance="core", kind="fact", q=None, a=None, try_it=None, at=None):
    return (text, importance, kind, q, a, try_it, at)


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

# ---- the creator swipe file: six short editing reels that form the "Video Editing" cluster with the two above

RAMP_CRAFT = {
    "pacing": "very fast", "difficulty": "intermediate", "cuts_per_min": 48.0,
    "style_tags": ["speed ramping", "beat sync", "time remapping"],
    "how_its_made": "A screen recording of the timeline: beat markers are tapped in on the kick drum, then each clip is "
                    "time-remapped so the slowest frame lands exactly on a marker. Cuts fall on the snare between them.",
    "techniques": [
        {"name": "Beat markers tapped on the kick", "category": "editing", "confidence": "high", "start_s": 1.2,
         "how_to": "Play the track and tap the marker key on every kick drum; nudge each marker onto the waveform peak.",
         "evidence": "A row of markers appears over the music track, one per kick."},
        {"name": "Ramp bottoms out on the beat", "category": "editing", "confidence": "high", "start_s": 5.8,
         "how_to": "Time-remap 100% → 25% over 6 frames so the slowest frame sits on the marker, then back to 100%.",
         "evidence": "Motion slows to a crawl exactly as the kick hits, then snaps back."},
        {"name": "Shot at 60 fps for ramp headroom", "category": "capture", "confidence": "medium", "start_s": -1,
         "how_to": "Film at 60 fps (or higher) on a 24 or 30 fps timeline so the slow part stays smooth.",
         "evidence": "Slowed sections stay smooth with no duplicated frames."},
        {"name": "Eased speed curves", "category": "editing", "confidence": "high", "start_s": 9.4,
         "how_to": "Drag the Bezier handles on the speed graph so the change eases in and out instead of stepping.",
         "evidence": "The speed graph on screen shows smooth S-curves, not sharp corners."},
        {"name": "Cuts on the snare", "category": "editing", "confidence": "medium", "start_s": 12.0,
         "how_to": "Place hard cuts on the snare between kicks so ramps and cuts alternate with the rhythm.",
         "evidence": "Clip changes land on the off-beat snare hits."},
    ]}

GRADE_CRAFT = {
    "pacing": "medium", "difficulty": "intermediate", "cuts_per_min": 18.0,
    "style_tags": ["colour grading", "teal and orange", "before/after"],
    "how_its_made": "A screen recording of a three-node colour grade, with a split-screen wipe between the flat log "
                    "footage and the graded shot after each node. The vectorscope stays on screen throughout.",
    "techniques": [
        {"name": "Node 1: balance before style", "category": "color", "confidence": "high", "start_s": 2.0,
         "how_to": "Set white balance and exposure first, using the parade scope until the RGB channels line up.",
         "evidence": "Parade scope channels are levelled before any look is added."},
        {"name": "Node 2: protect skin tones", "category": "color", "confidence": "high", "start_s": 9.5,
         "how_to": "Key the skin with a qualifier and keep it on the vectorscope's skin line while the rest shifts.",
         "evidence": "A highlighted skin mask and a vectorscope trace sitting on the skin-tone line."},
        {"name": "Node 3: split-tone shadows and highlights", "category": "color", "confidence": "high", "start_s": 16.0,
         "how_to": "Push the shadows wheel towards teal and the highlights wheel towards orange, a little at a time.",
         "evidence": "Colour wheels move in opposite directions; shadows cool while highlights warm."},
        {"name": "Before/after wipe after each node", "category": "editing", "confidence": "high", "start_s": 0.5,
         "how_to": "Animate a vertical wipe between the ungraded and graded clip after each step.",
         "evidence": "A sliding split-screen reveals the graded image."},
    ]}

FOOD_CRAFT = {
    "pacing": "medium", "difficulty": "beginner", "cuts_per_min": 30.0,
    "style_tags": ["overhead shots", "food b-roll", "match cuts", "foley"],
    "how_its_made": "Four overhead phone shots of one dish, filmed straight down next to a window: the wide table, "
                    "hands coming in, a pour, and a close detail. Cuts match on hand movement and every action has foley.",
    "techniques": [
        {"name": "Straight-down top shot", "category": "camera", "confidence": "high", "start_s": 0.0,
         "how_to": "Hold or mount the phone parallel to the table; turn on the grid and level it so edges stay square.",
         "evidence": "Table edges are perfectly parallel to the frame."},
        {"name": "Four-shot sequence", "category": "editing", "confidence": "high", "start_s": 0.0,
         "how_to": "Film a wide, hands entering, the key action (a pour or a cut), then a tight detail. Edit in that order.",
         "evidence": "Exactly four set-ups, each tighter than the last."},
        {"name": "Side window light", "category": "camera", "confidence": "medium", "start_s": -1,
         "how_to": "Put the window to one side, switch off overhead lights, and bounce with a white card opposite.",
         "evidence": "Soft shadows fall consistently to one side."},
        {"name": "Match cut on the hand movement", "category": "transition", "confidence": "high", "start_s": 4.6,
         "how_to": "Cut mid-gesture so the hand's motion carries from one shot into the next.",
         "evidence": "The reach starts in one shot and finishes in the next."},
        {"name": "Close-mic foley", "category": "audio", "confidence": "medium", "start_s": 7.2,
         "how_to": "Re-record the pour, the knife and the plate close to the mic and lay them on the matching frames.",
         "evidence": "Crisp, close sounds that are louder than the room tone."},
    ]}

AERIAL_CRAFT = {
    "pacing": "slow", "difficulty": "intermediate", "cuts_per_min": 10.0,
    "style_tags": ["drone", "reveal shot", "parallax"],
    "how_its_made": "The drone starts low behind a line of trees and flies backwards while rising, so the foreground "
                    "slides away faster than the landscape behind it and the road is revealed. The reveal frame is held.",
    "techniques": [
        {"name": "Start behind a foreground obstruction", "category": "camera", "confidence": "high", "start_s": 0.0,
         "how_to": "Open with trees, a ridge or a wall filling the bottom of the frame so there is something to clear.",
         "evidence": "The first second is mostly foliage."},
        {"name": "Pull back and rise together", "category": "camera", "confidence": "high", "start_s": 0.8,
         "how_to": "Fly backwards and climb at the same time, slowly, so near objects move faster than far ones.",
         "evidence": "Foreground trees shift far faster than the fields behind."},
        {"name": "Slow, steady stick input", "category": "camera", "confidence": "medium", "start_s": -1,
         "how_to": "Use a cinematic (slow) flight mode and an ND filter so the move is smooth and motion blur looks natural.",
         "evidence": "Constant speed with no jerks or stops."},
        {"name": "Hold the reveal frame", "category": "editing", "confidence": "medium", "start_s": 6.5,
         "how_to": "Let the final composition breathe for about two seconds before cutting.",
         "evidence": "The finished frame stays on screen for 2 s."},
    ]}

NEON_CRAFT = {
    "pacing": "fast", "difficulty": "intermediate", "cuts_per_min": 36.0,
    "style_tags": ["night b-roll", "shutter drag", "reflections"],
    "how_its_made": "Handheld night shots of a wet, neon-lit street with a slow shutter, so signs and passing lights "
                    "smear into streaks. Low angles catch the reflections, and cuts follow the bass line.",
    "techniques": [
        {"name": "Dragged shutter on moving light", "category": "camera", "confidence": "high", "start_s": 2.1,
         "how_to": "Set a 360° shutter (1/25 s at 25 fps) and pan with passing lights so they smear into streaks.",
         "evidence": "Light trails stretch across the frame while the street stays readable."},
        {"name": "Wet ground for reflections", "category": "camera", "confidence": "high", "start_s": 0.0,
         "how_to": "Shoot after rain (or spray the ground) and drop the camera to ankle height.",
         "evidence": "Every sign appears twice: once above, once in the puddles."},
        {"name": "Wide aperture for bokeh", "category": "capture", "confidence": "medium", "start_s": 5.4,
         "how_to": "Open up to f/1.8 and focus close so the background neon turns into soft discs.",
         "evidence": "Out-of-focus lights render as round discs."},
        {"name": "Cuts on the bass line", "category": "editing", "confidence": "medium", "start_s": 8.0,
         "how_to": "Mark the bass notes and cut on them rather than on the hi-hats.",
         "evidence": "Shot changes line up with the low notes."},
    ]}

SPLASH_CRAFT = {
    "pacing": "slow", "difficulty": "beginner", "cuts_per_min": 8.0,
    "style_tags": ["slow motion", "high frame rate", "backlighting"],
    "how_its_made": "Water splashes filmed at 120 fps against a low sun, then conformed to a 24 fps timeline so they "
                    "play five times slower with every frame used. The clip starts in real time and ramps into slow motion.",
    "techniques": [
        {"name": "Shoot 120 fps, fast shutter", "category": "capture", "confidence": "high", "start_s": -1,
         "how_to": "Record at 120 fps with a 1/250 s shutter so each droplet is crisp.",
         "evidence": "Droplets are sharp with no motion smear."},
        {"name": "Conform 120 to 24", "category": "editing", "confidence": "high", "start_s": 1.5,
         "how_to": "Interpret the clip as 24 fps (or set it to 20% speed) so every recorded frame plays: no frame blending.",
         "evidence": "Smooth 5× slow motion with no ghosting."},
        {"name": "Backlit by a low sun", "category": "camera", "confidence": "high", "start_s": 0.0,
         "how_to": "Shoot into the sun near sunset so the water glows; expose for the highlights.",
         "evidence": "Droplets glow orange against a darker background."},
        {"name": "Ramp from real time into slow motion", "category": "editing", "confidence": "medium", "start_s": 1.4,
         "how_to": "Play the approach at 100%, then ramp to 20% a few frames before the impact.",
         "evidence": "Speed drops right before the splash."},
        {"name": "Designed splash and low whoosh", "category": "audio", "confidence": "medium", "start_s": 1.6,
         "how_to": "Replace the slowed audio with a pitched-down splash and a soft whoosh under the impact.",
         "evidence": "Deep, slowed splash sound instead of the real one."},
    ]}

PODCAST_TITLE = "How we got our first 1,000 users without ads | Zero Ad Budget, ep. 41"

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
    ("youtube", "zeroadbudget.fm", "Startups", PODCAST_TITLE,
     "A 42-minute interview with the founder of a small shared-shopping-list app on going from 0 to 1,000 weekly users "
     "with no ad spend: answering questions in communities, short product clips, inviting the waitlist in batches, and "
     "building sharing into the core action. They also cover what flopped and the one number they tracked.",
     ["first users", "distribution", "podcast", "growth"], False, 21300, [
         P("The first ten users were friends of friends, each onboarded on a video call while the founder watched.",
           "supporting", "tactic", at=105.0),
         P("Most early signups came from answering questions in communities in full, with the product mentioned last.",
           "core", "tactic", "Where did most of their early signups come from?",
           "Answering community questions completely, with the product mentioned only at the end.",
           "Answer one question in a community this week without linking anything.", at=318.0),
         P("Keep a list of every thread where someone describes your problem, and reply within the hour.", "supporting",
           "tactic", at=552.0),
         P("Twenty short clips, each showing the app solving one problem, with the result in the first three seconds.",
           "core", "tactic", "What made their short product clips work?",
           "Each showed one problem solved, with the result visible in the first three seconds.",
           "Record a 15-second clip that opens on the finished result.", at=764.0),
         P("The best clip was a silent before-and-after, with no talking at all.", "supporting", "fact", at=968.0),
         P("A short weekly changelog post brought a signup bump every Friday.", "supporting", "tactic", at=1172.0),
         P("Invite the waitlist in batches of 50 so you can talk to every new user.", "core", "tactic",
           "Why invite a waitlist in small batches?", "So you can talk to every new user and fix what they hit.",
           at=1398.0),
         P("Build sharing into the core action (inviting your household) instead of bolting on a referral bonus.",
           "core", "principle", "What beats a referral bonus for word of mouth?",
           "Making sharing part of the core action, so using the product means inviting someone.", at=1606.0),
         P("Track one number: weekly active households. Signups alone flattered them.", "core", "principle",
           "Why track weekly active users instead of signups?", "Signups look good while people quietly stop using it.",
           at=1811.0),
         P("A big launch-day spike brought plenty of signups, but only about 4% were still active a month later.",
           "supporting", "fact", at=2017.0),
         P("One small server and a SQLite file ran everything for the first year, so the runway lasted.", "supporting",
           "fact", at=2236.0),
         P("Keep doing things that don't scale until one channel brings users three weeks in a row, then double down.",
           "core", "principle", "When should you double down on a growth channel?",
           "When it has brought users three weeks in a row.",
           "List your channels and mark which brought users in each of the last three weeks.", at=2431.0),
     ], {"_duration_s": 2534.0, "format": "podcast interview", "entities": []}),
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
    ("instagram", "slowmo.sunday", "Video Editing", "120 fps to 24: buttery slow-motion splashes",
     "An editor films water splashes at 120 fps into a low sun, conforms the footage to a 24 fps timeline for clean "
     "5× slow motion, and ramps from real time into it just before the impact.",
     ["slow motion", "frame rates", "b-roll"], True, 98300, [
         P("Film at 120 fps and conform to 24 fps: every recorded frame plays, so the slow motion is 5× and smooth.",
           "core", "fact", "Why conform 120 fps footage to 24 fps?",
           "Every recorded frame plays back, giving smooth 5× slow motion without blended frames."),
         P("Use a fast shutter (about 1/250 s) so each droplet is sharp; slow motion shows every smear.", "core",
           "tactic", "What shutter speed keeps slow-motion droplets sharp?", "A fast one, around 1/250 s.",
           "Film a pour at your phone's highest frame rate in bright light and conform it to 24 fps."),
         P("Shoot into a low sun so the water lights up from behind.", "supporting", "tactic"),
         P("Play the approach in real time and ramp into slow motion just before the impact.", "supporting", "tactic"),
     ], {"craft": SPLASH_CRAFT, "_duration_s": 21.0, "hook": "This is 4 seconds of water, slowed down 5 times.",
         "format": "tutorial", "entities": []}),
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
    ("instagram", "beatcut.lab", "Video Editing", "Speed ramps that land on the beat",
     "A timeline walkthrough: tap a marker on every kick drum, time-remap each clip so its slowest frame sits on a "
     "marker, and cut on the snare in between. Smooth curves need footage shot at 60 fps or more.",
     ["speed ramp", "music sync", "transitions"], True, 76500, [
         P("Mark every kick drum first, then make each ramp's slowest frame land exactly on a marker.", "core", "tactic",
           "Where should the slowest frame of a speed ramp land?", "Exactly on a beat marker, usually the kick drum.",
           "Tap beat markers on a 15-second track and ramp three clips onto them."),
         P("Ease the speed curve in and out; a stepped change looks like a glitch.", "core", "principle",
           "Why ease a speed ramp's curve?", "A sudden speed step reads as a glitch; an eased curve reads as intent."),
         P("Shoot at 60 fps or higher so the slow part of the ramp stays smooth.", "supporting", "fact"),
         P("Alternate: ramps on the kick, hard cuts on the snare.", "supporting", "tactic"),
     ], {"craft": RAMP_CRAFT, "_duration_s": 24.0, "hook": "Your speed ramps feel off because they miss the beat.",
         "format": "tutorial", "entities": []}),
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
    ("instagram", "nodetree.color", "Video Editing", "Teal and orange in three nodes",
     "A colourist builds the classic teal-and-orange look in three steps: balance the shot with scopes, protect skin "
     "tones with a key, then push shadows teal and highlights orange. Each step is shown as a before/after wipe.",
     ["colour grading", "teal and orange", "skin tones"], True, 58900, [
         P("Balance first, style second: fix white balance and exposure before adding any look.", "core", "principle",
           "What comes before adding a look in a colour grade?", "Balancing: white balance and exposure, using scopes."),
         P("Key skin tones and keep them on the vectorscope's skin line while the rest shifts.", "core", "tactic",
           "How do you keep skin natural in a teal-and-orange grade?",
           "Key the skin and keep it on the vectorscope's skin-tone line.",
           "Grade one clip in three nodes: balance, skin key, then split-tone."),
         P("Teal and orange works because the two sit opposite each other on the colour wheel, so subjects pop.",
           "supporting", "fact"),
     ], {"craft": GRADE_CRAFT, "_duration_s": 32.0, "hook": "Three nodes. That's the whole teal-and-orange look.",
         "format": "tutorial", "entities": []}),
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
    ("instagram", "tablescape.reels", "Video Editing", "Overhead food B-roll in four shots",
     "A food creator films one dish from straight above with a phone next to a window: a wide, hands coming in, a "
     "pour, and a close detail, cut together on hand movements with close-mic foley.",
     ["food video", "b-roll", "overhead shots"], True, 133000, [
         P("Four shots tell the story: wide, hands entering, the key action, a close detail.", "core", "tactic",
           "What are the four shots of an overhead food sequence?",
           "A wide, hands entering, the key action, and a close detail.",
           "Film your next meal in four overhead shots and cut them in that order."),
         P("Cut mid-gesture so the hand's movement carries the eye into the next shot.", "core", "tactic",
           "Where should you cut between two food shots?", "Mid-gesture, so the hand's motion carries across the cut."),
         P("One side window and a white card beat any ring light for food.", "supporting", "tactic"),
         P("Re-record the sounds close to the mic; real kitchen audio is too quiet and too roomy.", "supporting", "tactic"),
     ], {"craft": FOOD_CRAFT, "_duration_s": 18.0, "hook": "Four shots. That's all a food reel needs.",
         "format": "tutorial", "entities": []}),
    ("hn", "news.ycombinator.com", "AI & Dev Tools", "Show HN: You probably don't need a queue. Postgres can do it",
     "A write-up on using Postgres as a job queue with SELECT … FOR UPDATE SKIP LOCKED. Commenters compare it to "
     "Redis and Kafka and agree it covers most apps until thousands of jobs a second.",
     ["postgres", "job queue", "architecture"], False, None, [
         P("SELECT … FOR UPDATE SKIP LOCKED lets many workers pull jobs from one table without clashing.", "core", "fact",
           "Which Postgres clause makes a table work as a job queue?", "SELECT … FOR UPDATE SKIP LOCKED."),
         P("One fewer moving part beats theoretical scale you may never need.", "core", "principle",
           "Why use Postgres as a queue before adding Redis or Kafka?", "Fewer moving parts; it scales far enough for most apps."),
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
    ("instagram", "afterdark.cuts", "Video Editing", "Neon night B-roll with a dragged shutter",
     "A night shooter drags the shutter to smear neon and car lights into streaks, shoots low over wet ground for "
     "reflections, opens the aperture for bokeh, and cuts on the bass line.",
     ["night video", "shutter speed", "b-roll"], True, 69400, [
         P("A slower shutter (360°, about 1/25 s at 25 fps) smears moving lights into streaks.", "core", "fact",
           "How do you turn moving lights into streaks on video?", "Drag the shutter: about 1/25 s at 25 fps."),
         P("Wet ground doubles every light; get the camera down to ankle height.", "core", "tactic",
           "How do you double the neon in a night shot?", "Shoot low over wet ground so it reflects the lights.",
           "Shoot five night clips at ankle height after it rains."),
         P("Cut on the bass line, not the hi-hats, for a calmer night mood.", "supporting", "tactic"),
     ], {"craft": NEON_CRAFT, "_duration_s": 20.0, "hook": "Same street, same camera. One setting changed.",
         "format": "tutorial", "entities": []}),
    ("hn", "news.ycombinator.com", "Startups", "Show HN: I replaced a $40/month SaaS stack with one SQLite file",
     "A solo developer moved analytics, forms and a mailing list into one SQLite-backed app. The thread weighs "
     "the savings against backups, concurrency and the cost of their own time.",
     ["sqlite", "indie hacking", "costs"], False, None, [
         P("For a single-server app, SQLite handles far more traffic than most side projects ever see.", "core", "fact",
           "Why is SQLite enough for most side projects?", "On one server it handles far more traffic than they get."),
         P("Count your own maintenance hours before cancelling a tool to save money.", "supporting", "principle"),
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
    ("instagram", "skyline.frames", "Video Editing", "The drone reveal: fly back and up for parallax",
     "A drone pilot shows the reveal shot: start low behind trees, then fly backwards and climb at once so the "
     "foreground slides away faster than the landscape, and hold the final frame.",
     ["drone", "camera moves", "parallax"], True, 81200, [
         P("Start behind something in the foreground; a reveal needs something to clear.", "core", "principle",
           "What does a drone reveal shot need in its first frame?", "A foreground obstruction to clear, like trees."),
         P("Fly backwards and climb at the same time: near objects move faster than far ones, which reads as depth.",
           "core", "fact", "Why does pulling back and rising create depth?",
           "Near objects move faster than far ones: parallax."),
         P("Use the slow flight mode and an ND filter so the move is smooth and the blur looks natural.", "supporting",
           "tactic", try_it="Fly one 6-second reveal in slow mode and hold the last frame for 2 seconds."),
     ], {"craft": AERIAL_CRAFT, "_duration_s": 15.0, "hook": "Every drone shot looks flat until you do this.",
         "format": "tutorial", "entities": []}),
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
    ("instagram", "plain.money", "Money", "The rule of 72: napkin maths for compounding",
     "An animation stacks coins year by year to show returns on returns overtaking contributions. Divide 72 by "
     "the yearly rate to estimate how many years money takes to double.",
     ["compounding", "rule of 72", "saving"], True, 54700, [
         P("Divide 72 by the yearly rate to estimate how many years money takes to double.", "core", "principle",
           "How do you estimate how long money takes to double?", "Divide 72 by the yearly percentage rate."),
         P("Starting early beats starting big because growth compounds on itself.", "core", "principle",
           "Why does starting early matter so much with compounding?", "Returns earn returns, so time multiplies growth."),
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

# Thumbnails: items listed here use their free stock photo (app/sample_assets, credited in CREDITS.md there),
# cover-cropped to the item's aspect; everything else gets generated gradient art.
PHOTOS = {
    "The 3-second hook formula behind most viral reels": "hook.jpg",
    PODCAST_TITLE: "podcast.jpg",
    "One whip-pan transition that makes any clip look expensive": "whip.jpg",
    "120 fps to 24: buttery slow-motion splashes": "splash.jpg",
    "The pasta-water trick restaurant cooks swear by": "pasta.jpg",
    "Zone 2: the boring workout that adds years": "run.jpg",
    "Speed ramps that land on the beat": "timeline.jpg",
    "I shipped an app in a weekend with an AI pair programmer": "code.jpg",
    "Teal and orange in three nodes": "grade.jpg",
    "Octopuses have three hearts, and one stops when they swim": "octopus.jpg",
    "J-cuts: the invisible edit pros use in every interview": "interview.jpg",
    "Overhead food B-roll in four shots": "foodphone.jpg",
    "Why the sky is blue (and sunsets aren't) in 60 seconds": "sky.jpg",
    "Neon night B-roll with a dragged shutter": "neon.jpg",
    "The 2-minute rule: why tiny habits beat big plans": "habit.jpg",
    "The drone reveal: fly back and up for parallax": "aerial.jpg",
    "Dark mode isn't inverted colours: 4 rules designers miss": "darkmode.jpg",
    "The rule of 72: napkin maths for compounding": "coins.jpg",
}

SWIPE_FILE = ["120 fps to 24: buttery slow-motion splashes", "Speed ramps that land on the beat",
              "Teal and orange in three nodes", "Overhead food B-roll in four shots",
              "The drone reveal: fly back and up for parallax", "Neon night B-roll with a dragged shutter"]

# (title A, title B, why they connect). The LAST one is the newest, so it's the connection Today shows.
LINKS = [
    ("Our first 100 users came from one Reddit comment", "The 3-second hook formula behind most viral reels",
     "Both win attention by giving value first: the hook promises a payoff, the comment answers before it pitches."),
    ("One whip-pan transition that makes any clip look expensive", "J-cuts: the invisible edit pros use in every interview",
     "Both hide the cut with sound: the whoosh sells the whip the way overlapping dialogue hides a J-cut."),
    ("Zone 2: the boring workout that adds years", "The rule of 72: napkin maths for compounding",
     "Same idea in two domains: small, steady inputs compounding over years beat short, intense bursts."),
    ("Speed ramps that land on the beat", "One whip-pan transition that makes any clip look expensive",
     "Both are time remapping: the whip ramps up to hide a cut, the beat ramp slows down to hit the kick drum."),
    ("120 fps to 24: buttery slow-motion splashes", "Speed ramps that land on the beat",
     "Both need high-frame-rate footage: 120 fps conformed to 24 is the same headroom that keeps a ramp's slow part smooth."),
    ("Neon night B-roll with a dragged shutter", "One whip-pan transition that makes any clip look expensive",
     "Both use motion blur on purpose: a dragged shutter smears the lights, a whip smears the cut."),
    ("Teal and orange in three nodes", "Neon night B-roll with a dragged shutter",
     "Both lean on complementary colour: teal against orange in the grade, cyan signs against warm street light at night."),
    ("Overhead food B-roll in four shots", "The drone reveal: fly back and up for parallax",
     "Both shoot from above to turn a scene into a clean layout, one at arm's length over a table, one 100 m over a road."),
    ("Overhead food B-roll in four shots", "J-cuts: the invisible edit pros use in every interview",
     "Both carry the viewer across the cut: a hand movement in one, sound that starts early in the other."),
    ("The drone reveal: fly back and up for parallax", "The 3-second hook formula behind most viral reels",
     "A reveal is an open loop with a camera: hide the payoff behind the trees, then deliver it."),
    (PODCAST_TITLE, "Our first 100 users came from one Reddit comment",
     "Same playbook, told twice: answer the question in full and mention the product last. The podcast scales it to 1,000."),
    (PODCAST_TITLE, "I shipped an app in a weekend with an AI pair programmer",
     "Ship small and cheap first: both kept the build tiny so all the effort could go into finding users."),
    (PODCAST_TITLE, "The 3-second hook formula behind most viral reels",
     "Their best product clips followed the hook formula: the result on screen in the first three seconds, the "
     "explanation after."),
]

COLLECTED = {  # collection -> [(title, "user" filed | "ai" suggested)]
    "Swipe file": [("120 fps to 24: buttery slow-motion splashes", "user"),
                   ("Speed ramps that land on the beat", "user"),
                   ("Teal and orange in three nodes", "user"),
                   ("Overhead food B-roll in four shots", "user"),
                   ("Neon night B-roll with a dragged shutter", "user"),
                   ("The drone reveal: fly back and up for parallax", "ai"),
                   ("One whip-pan transition that makes any clip look expensive", "ai")],
    "Content ideas": [("The 3-second hook formula behind most viral reels", "user"),
                      ("One whip-pan transition that makes any clip look expensive", "user"),
                      ("J-cuts: the invisible edit pros use in every interview", "ai")],
    "Projects": [("Show HN: I replaced a $40/month SaaS stack with one SQLite file", "user"),
                 ("Show HN: You probably don't need a queue. Postgres can do it", "ai"),
                 ("I shipped an app in a weekend with an AI pair programmer", "ai"),
                 (PODCAST_TITLE, "user")],
    "Learn": [("Octopuses have three hearts, and one stops when they swim", "user"),
              ("How a mechanical watch keeps time with zero electronics", "user"),
              ("Why the sky is blue (and sunsets aren't) in 60 seconds", "ai")],
    "DIY": [("The pasta-water trick restaurant cooks swear by", "ai")],
}

CONVERSATIONS = [
    ("What's the fastest way to get my first users?", [
        PODCAST_TITLE, "Our first 100 users came from one Reddit comment",
        "The 3-second hook formula behind most viral reels"],
     "Your saves agree: **lead with value, pitch last, and do it by hand at first.**\n\n"
     "- **Answer questions where your users already ask them.** Most of one founder's first 1,000 users came from "
     "replying to community threads in full and mentioning the product only at the end [1], the same move that got "
     "another founder 100 users from a single Reddit comment [2].\n"
     "- **Talk to every early user.** Invite a waitlist in batches of 50 so you can, and track weekly active users, "
     "not signups [1].\n"
     "- **Show the result in the first three seconds.** Short product clips worked when the outcome was on screen "
     "immediately and the explanation came after [1][3].\n\n"
     "Try this week: find three questions your product solves and answer them without a link."),
    ("How do editors make cuts feel invisible?", [
        "J-cuts: the invisible edit pros use in every interview", "One whip-pan transition that makes any clip look expensive"],
     "Both ideas in your saves lean on **sound and motion**:\n\n"
     "- **Split edits.** Start the next shot's audio before its picture (a J-cut) or let it run past the cut (an "
     "L-cut). Overlapping dialogue by 6–12 frames makes interview cuts disappear [1].\n"
     "- **Hide the cut in motion.** Whip both clips the same way, ramp speed into and out of the cut, and put a "
     "whoosh on the cut frame [2].\n\n"
     "Common thread: viewers follow sound and motion, not the cut point."),
    ("How do I make my B-roll look cinematic?", [
        "120 fps to 24: buttery slow-motion splashes", "Teal and orange in three nodes",
        "Neon night B-roll with a dragged shutter", "Speed ramps that land on the beat"],
     "Your swipe file has four tricks that work on almost any footage:\n\n"
     "- **Shoot at a high frame rate and conform it.** 120 fps played at 24 gives smooth 5× slow motion; keep the "
     "shutter fast (about 1/250 s) so details stay sharp [1].\n"
     "- **Grade in three steps.** Balance with scopes, protect skin tones with a key, then push shadows teal and "
     "highlights orange [2].\n"
     "- **Use motion blur on purpose.** At night, a 360° shutter smears lights into streaks, and wet ground doubles "
     "them [3].\n"
     "- **Time it to the music.** Land each ramp's slowest frame on the kick drum and cut on the snare [4].\n\n"
     "Try this week: film one pour at your highest frame rate and conform it to 24 fps."),
]

DIGEST = ([
    "The 3-second hook formula behind most viral reels", PODCAST_TITLE,
    "120 fps to 24: buttery slow-motion splashes", "Octopuses have three hearts, and one stops when they swim",
    "The rule of 72: napkin maths for compounding"],
    "### Attention is earned in seconds\n- Open on a surprise, promise something specific, and hold the payoff for "
    "the end [1].\n- The same rule sold a product: clips that showed the result in the first three seconds brought "
    "users without ads [2].\n\n"
    "### Your swipe file grew\n- Shoot at 120 fps and conform to 24 for smooth 5× slow motion [3].\n\n"
    "### Worth knowing\n- An octopus's body heart stops while it swims, which is why it would rather crawl [4].\n"
    "- Divide 72 by the yearly rate to see how long money takes to double [5].")

SYNTHESES = {
    "Video Editing": ([
        "J-cuts: the invisible edit pros use in every interview", "One whip-pan transition that makes any clip look expensive",
        "Speed ramps that land on the beat", "120 fps to 24: buttery slow-motion splashes",
        "Teal and orange in three nodes", "Neon night B-roll with a dragged shutter"],
        "- Sound leads the picture: J-cuts and L-cuts hide edits inside a conversation [1].\n"
        "- Motion hides cuts too: matched whip pans plus speed ramps put the edit in the blur [2].\n"
        "- Time is a creative tool: ramps land on the beat [3], and 120 fps conformed to 24 gives clean slow motion [4].\n"
        "- Look comes last: balance first, then split-tone teal and orange [5]; at night, drag the shutter so lights "
        "streak [6]."),
    "Startups": ([
        PODCAST_TITLE, "Our first 100 users came from one Reddit comment",
        "Show HN: I replaced a $40/month SaaS stack with one SQLite file"],
        "- First users come from helping in public: answer the question fully, mention the product last [1][2].\n"
        "- Talk to every early user, and track weekly active users rather than signups [1].\n"
        "- Keep costs tiny so the runway lasts: one server and SQLite go a long way [1][3]."),
    "AI & Dev Tools": ([
        "I shipped an app in a weekend with an AI pair programmer", "Stop writing prompts. Write briefs.",
        "Show HN: You probably don't need a queue. Postgres can do it"],
        "- Brief the AI like a new colleague: context, goal, and one example of good output [2].\n"
        "- Spec and tests first, then small commits you can revert [1].\n"
        "- Prefer boring infrastructure: Postgres can be your queue until thousands of jobs a second [3]."),
}

PROFILE = """## Interests
- Short-form video craft: hooks, cuts, transitions, slow motion and colour (keeps a swipe file; stars most of these)
- Getting first users without ads, and building with AI and boring, dependable tools (Postgres, SQLite)

## What they act on
- Concrete editing techniques they can copy, and "try this week" tactics about getting first users

## What they skip
- Not enough signal yet

## Goals and projects
- Seems to be shipping a small product and growing an audience with video

## Preferred takeaways
- Exact numbers and steps (frames, frame rates, ratios, minutes) over general advice"""
