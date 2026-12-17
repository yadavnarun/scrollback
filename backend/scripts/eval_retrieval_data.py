"""Corpus and labelled queries for scripts/eval_retrieval.py.

The corpus is the sample library (app/sample_content.py, 26 items) plus EXTRA below: made-up but realistic saves,
many of them deliberately close to a sample item (salting pasta water next to the pasta-water emulsion trick, L-cuts
next to J-cuts, quartz next to mechanical watches, HIIT next to zone 2...) so a model has to tell near neighbours apart.
About one in eight is Hindi (Devanagari) and one is a romanized-Hindi (Hinglish) transcript, as real libraries have.

QUERIES are phrased the way people type into Search or Ask. Each lists the titles that answer it (any of them
counts as relevant). NO_ANSWER queries are about things the library doesn't contain: the right result is nothing,
which is the search reranker's job (it drops meaning-only matches that aren't really about the query).
"""

# (title, kind, lang, summary, tags, key points, transcript)
EXTRA = [
    ("Your reel's first frame is also its thumbnail", "instagram", "en",
     "A creator explains that the first frame doubles as the grid thumbnail, so it should be a readable, high-contrast "
     "still with the topic in a few words, not a blurry mid-motion frame.",
     ["thumbnails", "instagram grid", "cover image"],
     ["Pick a first frame that works as a still: sharp, high contrast, topic readable at grid size.",
      "Avoid motion blur on frame one; the grid shows it frozen.",
      "Set a custom cover when the first frame can't do both jobs."],
     "People forget that whatever is on screen in frame one becomes your thumbnail on the profile grid. If that frame "
     "is a blurry hand wave, your grid looks like a mess. I now plan the first frame like a poster: big face, three "
     "words of text, bright background. Then the motion starts."),
    ("YouTube titles that get clicks without clickbait", "youtube", "en",
     "A YouTuber shares how they write titles: lead with the viewer's problem, promise a concrete outcome, keep it under "
     "60 characters, and make sure the video pays off the title in the first minute.",
     ["titles", "youtube", "click-through rate"],
     ["Lead the title with the viewer's problem, not your channel's topic.",
      "Promise a concrete, checkable outcome; vague titles get skipped.",
      "Pay the title off in the first minute or viewers leave and the video sinks."],
     "Click-through rate is mostly title and thumbnail. I write twenty titles for every video. The winners always name "
     "a problem the viewer already has, then a specific result. Clickbait works once; then retention tanks because the "
     "video doesn't deliver, and the algorithm stops showing it."),
    ("Cold emails that landed our first B2B customers", "web", "en",
     "A B2B founder describes the cold email that got their first ten paying customers: three sentences, one specific "
     "observation about the prospect's company, and a question instead of a demo request.",
     ["cold email", "sales", "b2b", "first customers"],
     ["Keep the cold email to three sentences with one specific observation about their company.",
      "End with a question they can answer in one line, not a request for a 30-minute demo.",
      "Send fifty a week by hand before automating anything."],
     "We sold to finance teams, so communities were useless. What worked was cold email, written by hand. Each one "
     "mentioned something real, like a job posting for a role our tool replaced. Reply rate went from one percent to "
     "nine. Ten of those replies became our first paying customers within two months."),
    ("Product Hunt launch postmortem: 2,000 upvotes, 30 real users", "web", "en",
     "A maker reviews their number-one Product Hunt launch: thousands of visits and upvotes, but only about 30 people "
     "still using the product two weeks later, and what they would do differently.",
     ["product hunt", "launch", "retention"],
     ["Launch-day traffic is mostly other makers browsing, not your customers.",
      "Only about 30 of 4,000 signups were active two weeks later.",
      "Have onboarding and a way to talk to new users ready before launch day."],
     "We were product of the day and I thought we'd made it. Four thousand signups in 48 hours. Two weeks later, thirty "
     "people were still logging in. The launch audience is makers and hunters, not people with our problem. It was "
     "great for backlinks and a terrible way to find users."),
    ("Charge more than you think for your first SaaS", "x", "en",
     "A thread arguing that first-time founders underprice: a higher price filters for serious customers, funds "
     "support, and is easier to lower than to raise.",
     ["pricing", "saas", "startups"],
     ["Underpricing attracts the customers who churn and complain the most.",
      "It is easier to discount a high price than to raise a low one.",
      "Price on the value of the problem solved, not on your costs."],
     "Every founder I advise prices at nine dollars a month because they are scared. Then they need thousands of "
     "customers to pay one salary. Double it. The people who leave over price were never going to stay."),
    ("Six months of building in public on X", "x", "en",
     "A solo developer reports what building in public did for them: steady follower growth from screenshots and "
     "revenue updates, a handful of early customers, and the cost of oversharing.",
     ["building in public", "twitter", "audience"],
     ["Screenshots of real progress outperform opinions and threads.",
      "Monthly revenue updates brought the most new followers.",
      "Building in public found early customers, but distribution still came from search later."],
     "I posted every day for six months. Progress screenshots did best. Revenue posts got shared the most. It got me "
     "maybe twenty early customers and a lot of feedback, but it was not a growth engine on its own."),
    ("Light trails: long exposure on a highway at night", "instagram", "en",
     "A photographer shows how to shoot car light trails from a bridge: tripod, ISO 100, f/11 and a 10 to 20 second "
     "exposure, timed for when traffic is heaviest.",
     ["long exposure", "night photography", "light trails"],
     ["Use a tripod, ISO 100 and f/11, and expose for 10 to 20 seconds.",
      "Shoot just after sunset, when the sky still has colour.",
      "Use a 2-second timer so pressing the shutter doesn't shake the frame."],
     "Set up on a bridge over a busy road. Manual mode, ISO 100, aperture f/11, shutter twenty seconds. The cars "
     "disappear and only their lights stay as red and white streaks. Blue hour gives you a sky that isn't black."),
    ("What 240 fps on your phone really means", "youtube", "en",
     "A tech reviewer compares phone slow motion with a real high-speed camera: phones often interpolate frames, need "
     "very bright light, and drop resolution at their highest frame rates.",
     ["slow motion", "smartphone", "high-speed camera"],
     ["Phone slow motion at 240 fps usually drops to 1080p or lower.",
      "High frame rates need lots of light because the shutter is short.",
      "Some phones interpolate frames instead of capturing them, which smears fast motion."],
     "I put a phone next to a real high-speed camera and filmed a balloon popping. The phone's 240 fps looks fine "
     "outdoors but turns to noisy mush indoors. And at 960 fps, most of those frames are made up by software."),
    ("Match cuts: connecting two scenes by shape", "instagram", "en",
     "An editor explains match cuts: cutting between two shots that share a shape, motion or colour so the edit feels "
     "like a continuation, with examples from famous films.",
     ["match cut", "editing", "film language"],
     ["A match cut joins two shots through a shared shape, movement or colour.",
      "Plan match cuts while shooting: frame both shots with the object in the same place.",
      "Use them sparingly; one good match cut per video is memorable, five are a gimmick."],
     "The bone becomes a spaceship. That's a match cut. The eye follows the shape across the cut, so the brain reads "
     "two scenes as one idea. For your own videos, line up the subject in the same spot of the frame in both shots."),
    ("L-cuts in documentary interviews", "youtube", "en",
     "A documentary editor shows L-cuts, where the interview audio keeps playing over the next shot of b-roll, and "
     "how they differ from J-cuts, where the next audio starts before the picture.",
     ["l-cut", "split edit", "interviews", "documentary"],
     ["In an L-cut the audio of shot A continues over the picture of shot B.",
      "A J-cut is the opposite: shot B's audio starts under shot A.",
      "L-cuts let a speaker's sentence finish over b-roll, so the edit doesn't feel chopped."],
     "Most beginner interviews cut picture and sound at the same time, and it feels jumpy. Let the speaker's voice "
     "carry on over the b-roll for a second. That's an L-cut. Together with J-cuts these split edits make an "
     "interview flow like a conversation."),
    ("Grading skin tones in DaVinci Resolve", "youtube", "en",
     "A colourist shows how to keep skin natural while grading: use the vectorscope skin-tone line, isolate skin with "
     "a qualifier, and grade the background separately.",
     ["color grading", "skin tones", "davinci resolve", "vectorscope"],
     ["Skin tones of every ethnicity sit near the vectorscope's skin-tone line.",
      "Qualify skin in a separate node so a stylised look doesn't turn faces green.",
      "Check the grade on a phone screen, where most people will watch."],
     "Push teal into the shadows and faces turn grey. So I key the skin, protect it in its own node, and nudge it "
     "towards the skin line on the vectorscope. The background can go as stylised as you want."),
    ("LUTs explained: why your log footage looks flat", "instagram", "en",
     "A short explainer on log profiles and LUTs: log footage looks washed out on purpose to keep dynamic range, and a "
     "conversion LUT maps it back to normal contrast before creative grading.",
     ["luts", "log footage", "color grading"],
     ["Log profiles look flat because they keep highlight and shadow detail.",
      "Apply a conversion LUT first, then grade; don't use a creative LUT as the only step.",
      "Expose log footage a little brighter to keep noise out of the shadows."],
     "If your footage looks grey and flat, you probably shot in log. That's normal. Put the camera maker's conversion "
     "LUT on first, then do your look on top."),
    ("Sound design: layering whooshes and risers", "youtube", "en",
     "A sound designer shows how to build transition sounds from layers: a low boom, a mid whoosh and a high riser, "
     "panned with the motion and cut to land on the visual hit.",
     ["sound design", "transitions", "whoosh"],
     ["Build a transition sound from three layers: low boom, mid whoosh, high riser.",
      "Pan the whoosh in the direction of the on-screen motion.",
      "The loudest point must land exactly on the visual cut."],
     "A single stock whoosh sounds cheap. Stack three. The riser builds tension, the whoosh carries the movement, and "
     "the boom lands on the cut. Pan it left to right if the camera moves left to right."),
    ("Sourdough starter: feeding schedule and the float test", "reddit", "en",
     "Bakers explain how to keep a sourdough starter healthy: feed it equal weights of flour and water, keep it warm, "
     "and use it at its peak; the float test is a rough guide at best.",
     ["sourdough", "bread", "fermentation"],
     ["Feed the starter equal weights of flour and water once or twice a day.",
      "Use the starter at its peak, when it has roughly doubled and domed.",
      "The float test is unreliable; watch the rise instead."],
     "My starter was sluggish for weeks. Moving it to a warmer spot near the oven fixed it. Feed one to one by weight, "
     "mark the jar with a rubber band, and bake when it has doubled."),
    ("Salt your pasta water (and how much)", "instagram", "en",
     "A chef answers how much salt to put in pasta water: about 1 percent by weight, because pasta absorbs it while it "
     "cooks and you can't season the inside later.",
     ["pasta", "seasoning", "salt"],
     ["Use about 10 g of salt per litre of water, roughly 1 percent.",
      "Pasta absorbs salted water as it cooks; you can't season the inside afterwards.",
      "Salt doesn't make water boil meaningfully faster; that's a myth."],
     "Salty like the sea is too much. One percent is the number. Ten grams per litre. The pasta drinks that water, so "
     "this is your only chance to season the noodle itself."),
    ("Dry-brine a steak overnight for a better crust", "youtube", "en",
     "A cook shows dry brining: salting a steak and leaving it uncovered in the fridge overnight, so the surface dries "
     "and browns faster in a very hot pan.",
     ["steak", "dry brine", "searing"],
     ["Salt the steak and leave it uncovered in the fridge overnight.",
      "A dry surface browns instead of steaming, so the crust forms faster.",
      "Sear in a smoking-hot cast iron pan and flip often."],
     "The fridge acts like a dehydrator. Next day the surface is dry and tacky, which means all the pan's heat goes "
     "into browning instead of boiling off water."),
    ("Vinaigrette that doesn't split: mustard as an emulsifier", "web", "en",
     "Why a vinaigrette separates and how mustard keeps it together: compounds in mustard coat oil droplets so they "
     "stay suspended in the vinegar.",
     ["vinaigrette", "emulsion", "salad dressing"],
     ["Oil and vinegar separate because the oil droplets merge back together.",
      "A teaspoon of mustard coats the droplets and keeps the dressing emulsified.",
      "Whisk the oil in slowly, or shake everything hard in a jar."],
     "Three parts oil, one part vinegar, a spoon of mustard, salt. Shake in a jar. The mustard is doing the real work "
     "here: it is an emulsifier, so the dressing stays creamy for days instead of splitting in minutes."),
    ("HIIT or zone 2 for fat loss?", "instagram", "en",
     "A trainer compares high-intensity interval training with easy zone 2 cardio for fat loss: total weekly calories "
     "matter most, HIIT is time-efficient, and zone 2 is easier to recover from.",
     ["hiit", "fat loss", "cardio"],
     ["For fat loss, total weekly activity and diet matter more than the type of cardio.",
      "HIIT is time-efficient but needs recovery days.",
      "Most people can do much more zone 2 per week without burning out."],
     "People ask me which burns more fat. Honestly, the one you'll actually do. HIIT twice a week, easy walks or "
     "rides the rest of the time, and fix your diet."),
    ("Find your zone 2 heart rate with the talk test", "youtube", "en",
     "A sports physiologist explains how to find zone 2 without a lab: you should be able to talk in full sentences "
     "but not sing, roughly 60 to 70 percent of max heart rate.",
     ["zone 2", "heart rate", "endurance"],
     ["Zone 2 is the pace where you can talk in full sentences but couldn't sing.",
      "It is roughly 60 to 70 percent of maximum heart rate for most people.",
      "Formulas like 180 minus age are rough; the talk test is good enough."],
     "You don't need a lactate test. Go out, ride or jog, and talk. If you can hold a conversation but would be "
     "embarrassed to sing, you're in zone 2. Stay there for 45 minutes, three or four times a week."),
    ("A fixed wake-up time beats sleeping in", "web", "en",
     "A sleep researcher argues that waking at the same time every day, weekends included, does more for energy than "
     "extra hours in bed, because it anchors the body clock.",
     ["sleep", "circadian rhythm", "energy"],
     ["Wake at the same time every day, weekends included.",
      "Get daylight within an hour of waking to anchor your body clock.",
      "Sleeping in on weekends causes 'social jet lag' on Monday."],
     "Your body clock runs on light and routine. If you sleep until eleven on Saturday, Monday morning feels like "
     "flying across time zones. Fix the wake time first; bedtime follows."),
    ("Creatine isn't just for muscles", "x", "en",
     "A thread on creatine research: besides strength training, studies suggest benefits for memory under sleep "
     "deprivation, with 3 to 5 g a day as the usual dose.",
     ["creatine", "supplements", "brain"],
     ["The usual dose is 3 to 5 g of creatine monohydrate a day; loading isn't needed.",
      "Some studies show better memory and reaction time when sleep deprived.",
      "It is one of the most studied supplements and considered safe for healthy adults."],
     "Creatine is the boring supplement that actually works. Five grams a day, every day, any time. The brain uses it "
     "too, which is why the sleep-deprivation studies are interesting."),
    ("Index funds vs picking stocks", "youtube", "en",
     "A personal-finance explainer on why most investors are better off in low-cost index funds than picking "
     "individual stocks: fees, diversification and the poor record of active managers.",
     ["index funds", "investing", "stocks"],
     ["Most active fund managers underperform the index over 15 years.",
      "Low fees compound just like returns do.",
      "Buy a broad index fund regularly and leave it alone."],
     "Every year someone beats the market, but it's rarely the same person twice. An index fund owns everything for "
     "almost no fee. Over decades, the fee difference alone is tens of thousands."),
    ("An emergency fund: three to six months, kept boring", "web", "en",
     "Why to keep three to six months of expenses in an easy-to-reach savings account before investing, and why it "
     "should earn little and stay boring.",
     ["emergency fund", "savings", "personal finance"],
     ["Keep three to six months of essential expenses in cash.",
      "Keep it in a separate savings account you won't spend from by accident.",
      "Build it before investing, so a surprise bill doesn't force you to sell."],
     "The emergency fund is not an investment. Its job is to be there when the car breaks. Three months if your job "
     "is stable, six if it isn't."),
    ("SKIP LOCKED: a job queue in Postgres", "web", "en",
     "A developer explains how SELECT ... FOR UPDATE SKIP LOCKED lets several workers take jobs from a Postgres table "
     "without stepping on each other, and when Redis or a real broker is still worth it.",
     ["postgres", "job queue", "skip locked", "background jobs"],
     ["FOR UPDATE SKIP LOCKED lets each worker claim a different row safely.",
      "A jobs table in the database you already run is enough for thousands of jobs a minute.",
      "Reach for a dedicated broker only when you need fan-out or very high throughput."],
     "You already have Postgres. Make a jobs table, and have each worker run select for update skip locked limit one. "
     "Rows another worker holds are skipped, so nobody does the same job twice. No Redis needed."),
    ("SQLite in production: WAL mode and backups", "web", "en",
     "A guide to running SQLite for a real web app: turn on WAL mode for concurrent reads, set a busy timeout, and "
     "back up continuously with Litestream.",
     ["sqlite", "databases", "production"],
     ["Turn on WAL mode so readers don't block the writer.",
      "Set a busy timeout so concurrent writes wait instead of failing.",
      "Stream backups to object storage continuously with Litestream."],
     "SQLite can serve a lot of traffic from one small server. The trick is pragma journal_mode equals WAL and a busy "
     "timeout of five seconds. Then Litestream copies every change to S3."),
    ("Cursor vs Copilot: AI coding assistants compared", "youtube", "en",
     "A developer compares AI coding assistants on a real project: inline completion, chat over the codebase, and "
     "multi-file edits, and where each one made mistakes.",
     ["ai coding", "copilot", "cursor", "developer tools"],
     ["Inline completion is best for boilerplate; chat is best for unfamiliar code.",
      "Multi-file edits save time but need careful review of every diff.",
      "Both assistants confidently invented APIs that don't exist."],
     "I built the same feature twice. The assistants were great at tests and glue code and bad at anything that "
     "needed knowing our domain. Review everything they write."),
    ("Writing a system prompt for a support bot", "web", "en",
     "A practical guide to system prompts for a customer-support chatbot: role, allowed actions, tone, escalation "
     "rules, and examples of good answers.",
     ["system prompt", "chatbot", "llm"],
     ["State what the bot may and may not do, and when to hand over to a human.",
      "Give two or three examples of ideal answers.",
      "Test the prompt on the worst real tickets, not the easy ones."],
     "Our first prompt said 'be helpful'. The bot promised refunds it couldn't give. The fix was explicit rules about "
     "what it can do and when it must escalate."),
    ("Vim motions that save time in any editor", "instagram", "en",
     "A developer shows five Vim motions worth learning even inside VS Code: ciw, dt, %, . to repeat, and jumping with "
     "relative line numbers.",
     ["vim", "keyboard shortcuts", "editor"],
     ["ciw changes the word under the cursor in two keystrokes.",
      "The dot command repeats your last change anywhere.",
      "Relative line numbers make jumps like 12j precise."],
     "You don't have to switch to Vim. Turn on Vim mode in your editor and learn five motions. Change inner word, "
     "delete till, matching bracket, dot to repeat. That's most of the speed."),
    ("Why is the sea blue? Not just the reflected sky", "web", "en",
     "An explainer on why large bodies of water look blue: water itself absorbs red light slightly, so deep water is "
     "blue even under a grey sky, with reflection adding on top.",
     ["ocean", "water", "light absorption"],
     ["Water absorbs red light a little, so thick layers look blue.",
      "The sky's reflection adds to the colour but isn't the main cause.",
      "Algae and sediment turn coastal water green or brown."],
     "Fill a white bathtub and the water looks faintly blue. That's not the sky; water molecules soak up a bit of red. "
     "Over many metres it adds up to deep blue."),
    ("How a quartz watch keeps time", "youtube", "en",
     "A teardown of a quartz watch: a battery makes a tiny quartz crystal vibrate 32,768 times a second, and a chip "
     "counts the vibrations to drive a stepper motor once a second.",
     ["quartz", "watches", "electronics"],
     ["The quartz crystal vibrates 32,768 times per second when powered.",
      "A chip divides that frequency down to one pulse per second.",
      "Quartz watches drift only seconds a month, far less than mechanical ones."],
     "Inside is a crystal shaped like a tiny tuning fork. Electricity makes it ring at exactly 32,768 hertz. Halve that "
     "fifteen times and you get one tick per second."),
    ("Cuttlefish camouflage: colour without seeing colour", "web", "en",
     "How cuttlefish change colour and texture in a fraction of a second using skin cells called chromatophores, even "
     "though they are thought to be colour-blind.",
     ["cuttlefish", "camouflage", "cephalopods"],
     ["Chromatophores are skin sacs of pigment that muscles stretch open or squeeze shut.",
      "Cuttlefish can change pattern in under a second.",
      "They are probably colour-blind, which makes their colour matching a puzzle."],
     "Each chromatophore is a tiny bag of pigment ringed by muscles. Pull the muscles and the colour spreads. "
     "Cuttlefish, squid and octopus all do this, controlled directly by nerves."),
    ("The Pomodoro technique: 25 minutes on, 5 off", "web", "en",
     "An overview of the Pomodoro technique: work in 25-minute focused blocks with 5-minute breaks, and a longer break "
     "after four rounds; useful for starting tasks you're avoiding.",
     ["pomodoro", "focus", "time management"],
     ["Work for 25 minutes on one task, then take a 5-minute break.",
      "After four rounds, take a longer 15 to 30 minute break.",
      "The timer makes starting easier because the commitment is small."],
     "Set a timer for twenty-five minutes. One task, no phone. When it rings, stand up for five. It's less about "
     "productivity science and more about making the start feel small."),
    ("Habit stacking: attach new habits to old ones", "youtube", "en",
     "A book summary on habit stacking: link a new habit to something you already do every day, and make it so small "
     "that it's hard to skip.",
     ["habits", "habit stacking", "behaviour change"],
     ["Use the formula: after I [current habit], I will [new habit].",
      "Start so small it feels silly, like one push-up.",
      "Never miss twice; one missed day is an accident, two is a new habit."],
     "After I pour my coffee, I'll write one sentence in my journal. That's it. The existing habit is the trigger, and "
     "the new one is tiny, so it survives bad days."),
    ("Pairing two fonts without a designer", "x", "en",
     "A designer's rules for font pairing: one serif with one sans, contrast in weight, matching x-heights, and never "
     "more than two families.",
     ["typography", "fonts", "design"],
     ["Pair one serif with one sans-serif, not two similar fonts.",
      "Use contrast in weight and size to create hierarchy.",
      "Two families is enough; a third almost always looks messy."],
     "The easiest pairing: a serif for headings, a neutral sans for body. Check that their x-heights roughly match so "
     "they sit well on the same line."),
    ("Contrast ratios for readable text (WCAG)", "web", "en",
     "An accessibility guide to text contrast: WCAG asks for 4.5:1 for body text and 3:1 for large text, and light grey "
     "on white is the most common failure.",
     ["accessibility", "contrast", "wcag", "ui design"],
     ["Body text needs a contrast ratio of at least 4.5:1.",
      "Large text (24 px or 19 px bold) needs at least 3:1.",
      "Light grey placeholder text on white usually fails."],
     "Designers love light grey text. Users with older eyes or a phone in sunlight can't read it. Run every text colour "
     "through a contrast checker before shipping."),
    ("FPV drone dives down a waterfall", "instagram", "en",
     "An FPV pilot breaks down a waterfall dive shot: a small cinewhoop with an action camera, a slow approach, "
     "a dive along the falling water, and stabilisation in post.",
     ["fpv", "drone", "waterfall"],
     ["Fly FPV in manual (acro) mode for smooth dives; it takes weeks of simulator practice.",
      "Follow the water down at the same speed it falls.",
      "Stabilise the footage in post with the camera's gyro data."],
     "This isn't a normal drone. It's FPV, flown with goggles. I match the speed of the water and roll at the bottom. "
     "Gyroflow takes out the shake afterwards."),
    ("Auto captions in CapCut in two taps", "instagram", "en",
     "A quick tutorial on adding automatic captions to a reel in CapCut, then fixing mistakes and styling the words so "
     "they are readable on mute.",
     ["captions", "capcut", "subtitles"],
     ["Use auto captions, then correct names and numbers by hand.",
      "Keep captions in the middle third, away from the app's buttons.",
      "Highlight the current word in a contrasting colour."],
     "Text, auto captions, choose the language, done. Then go through and fix the words it got wrong. Big font, "
     "centre of the screen, one or two lines at a time."),
    ("Interview lighting with one window", "youtube", "en",
     "A filmmaker lights an interview with only a window: place the subject at 45 degrees to it, add a white bounce on "
     "the other side, and turn off the room lights.",
     ["lighting", "interviews", "natural light"],
     ["Seat the subject at about 45 degrees to the window.",
      "Bounce light back into the shadow side with a white board.",
      "Turn off overhead lights so colours don't mix."],
     "A big window is the best softbox you'll ever own. Turn the person so the light hits one side of the face, and "
     "use a sheet of foam board to lift the shadows on the other side."),
    ("Teaching kids money with three jars", "web", "en",
     "A parent describes giving children pocket money split into three jars, spend, save and give, to make saving "
     "visible and teach delayed gratification.",
     ["kids", "pocket money", "saving"],
     ["Split pocket money into spend, save and give jars.",
      "Clear jars make saving visible to young children.",
      "Match what they save to teach how interest works."],
     "My kids get pocket money every Sunday and split it into three jars. When the save jar is full, I add ten percent. "
     "That's their first lesson in interest."),
    ("Grind size and why your coffee tastes sour or bitter", "reddit", "en",
     "Home baristas explain extraction: too coarse a grind under-extracts and tastes sour, too fine over-extracts and "
     "tastes bitter; adjust grind before anything else.",
     ["coffee", "extraction", "grind size"],
     ["Sour coffee is usually under-extracted: grind finer.",
      "Bitter coffee is usually over-extracted: grind coarser.",
      "Change one variable at a time, starting with grind size."],
     "If your espresso tastes sour, go finer. If it's bitter and harsh, go coarser. Water temperature and dose matter, "
     "but grind is the first knob to turn."),
    # ---- Hindi (Devanagari)
    ("रील का पहला 3 सेकंड: हुक कैसे लिखें", "instagram", "hi",
     "एक क्रिएटर बताते हैं कि रील के पहले तीन सेकंड में दर्शक तय करते हैं कि देखना है या नहीं, इसलिए शुरुआत किसी चौंकाने वाली "
     "बात से करें और स्क्रीन पर बड़े अक्षरों में वादा लिखें।",
     ["हुक", "रील", "कंटेंट"],
     ["पहले तीन सेकंड में चौंकाने वाली बात से शुरुआत करें।",
      "वादा स्क्रीन पर छह शब्दों से कम में लिखें, क्योंकि ज़्यादातर लोग बिना आवाज़ के देखते हैं।",
      "नमस्ते और परिचय काट दें, सीधे मुद्दे पर आएँ।"],
     "दोस्तों, सबसे बड़ी गलती यह है कि लोग रील की शुरुआत नमस्ते से करते हैं। दर्शक तीन सेकंड में स्क्रॉल कर देता है। पहले "
     "फ्रेम में ही सबसे दिलचस्प बात कहिए और उसे स्क्रीन पर बड़े अक्षरों में लिखिए।"),
    ("ज़ोन 2 कार्डियो क्या है और क्यों ज़रूरी है", "youtube", "hi",
     "एक फिटनेस कोच समझाते हैं कि ज़ोन 2 धीमी गति का कार्डियो है जिसमें आप बात कर सकते हैं, और यह दिल और माइटोकॉन्ड्रिया "
     "के लिए क्यों फायदेमंद है।",
     ["ज़ोन 2", "कार्डियो", "फिटनेस"],
     ["ज़ोन 2 वह गति है जिसमें आप आराम से बात कर सकें पर गा न सकें।",
      "हफ्ते में तीन से चार बार 45 मिनट ज़ोन 2 करें।",
      "यह माइटोकॉन्ड्रिया को मज़बूत करता है और लंबी उम्र से जुड़ा है।"],
     "बहुत से लोग सोचते हैं कि कसरत में पसीना और हांफना ज़रूरी है। लेकिन ज़ोन 2 में आप धीरे दौड़ते या साइकिल चलाते हैं, "
     "इतना कि बात कर सकें। यही धीमी कसरत लंबे समय में दिल को सबसे ज़्यादा फायदा देती है।"),
    ("पहले 100 ग्राहक कैसे पाएं", "youtube", "hi",
     "एक स्टार्टअप संस्थापक बताते हैं कि बिना विज्ञापन के पहले सौ ग्राहक कैसे मिले: व्हाट्सऐप ग्रुप में लोगों की मदद करके, "
     "हर नए ग्राहक से खुद बात करके, और रेफ़रल से।",
     ["स्टार्टअप", "ग्राहक", "ग्रोथ"],
     ["शुरुआती ग्राहक उन समुदायों में मिलते हैं जहाँ लोग पहले से अपनी समस्या पर बात करते हैं।",
      "हर नए ग्राहक से फ़ोन पर खुद बात करें।",
      "विज्ञापन पर पैसा तब खर्च करें जब लोग प्रोडक्ट इस्तेमाल करते रहें।"],
     "हमने विज्ञापन पर एक रुपया खर्च नहीं किया। व्हाट्सऐप और फेसबुक ग्रुप में लोगों के सवालों का जवाब दिया, और आख़िर में "
     "बताया कि हमारा ऐप यह काम करता है। पहले सौ ग्राहक ऐसे ही आए।"),
    ("स्लो मोशन वीडियो कैसे शूट करें", "instagram", "hi",
     "एक वीडियोग्राफ़र बताते हैं कि साफ़ स्लो मोशन के लिए ज़्यादा फ्रेम रेट पर शूट करें, तेज़ शटर रखें और भरपूर रोशनी में "
     "रिकॉर्ड करें।",
     ["स्लो मोशन", "फ्रेम रेट", "वीडियो"],
     ["120 fps पर शूट करके 24 fps की टाइमलाइन पर रखने से पाँच गुना धीमा वीडियो मिलता है।",
      "तेज़ शटर स्पीड रखें ताकि पानी की बूंदें धुंधली न हों।",
      "स्लो मोशन के लिए बहुत रोशनी चाहिए, इसलिए धूप में शूट करें।"],
     "पानी के छींटे स्लो मोशन में सबसे सुंदर लगते हैं। फ़ोन को 120 फ्रेम पर सेट करें, धूप में शूट करें, और एडिट में "
     "24 फ्रेम की टाइमलाइन पर रखें।"),
    ("चक्रवृद्धि ब्याज और 72 का नियम", "youtube", "hi",
     "एक वित्त शिक्षक समझाते हैं कि चक्रवृद्धि ब्याज में पैसा कैसे बढ़ता है और 72 के नियम से कैसे पता करें कि पैसा कितने "
     "साल में दोगुना होगा।",
     ["चक्रवृद्धि", "निवेश", "पैसा"],
     ["72 को ब्याज दर से भाग दें तो पता चलता है पैसा कितने साल में दोगुना होगा।",
      "8 प्रतिशत पर पैसा लगभग 9 साल में दोगुना होता है।",
      "जितनी जल्दी निवेश शुरू करें, चक्रवृद्धि का असर उतना बड़ा होता है।"],
     "मान लीजिए आपको आठ प्रतिशत ब्याज मिलता है। बहत्तर को आठ से भाग दीजिए, नौ। यानी नौ साल में आपका पैसा दोगुना। यही "
     "चक्रवृद्धि का जादू है।"),
    ("SIP क्या है: म्यूचुअल फंड में हर महीने निवेश", "youtube", "hi",
     "एक वीडियो जो समझाता है कि SIP में हर महीने तय रकम म्यूचुअल फंड में लगती है, जिससे बाज़ार के उतार-चढ़ाव का औसत "
     "निकल जाता है।",
     ["SIP", "म्यूचुअल फंड", "निवेश"],
     ["SIP में हर महीने एक तय रकम अपने आप निवेश होती है।",
      "बाज़ार गिरने पर उसी रकम में ज़्यादा यूनिट मिलती हैं।",
      "कम खर्च वाला इंडेक्स फंड शुरुआत के लिए अच्छा है।"],
     "SIP का मतलब है सिस्टमैटिक इन्वेस्टमेंट प्लान। हर महीने पाँच हज़ार रुपये अपने आप फंड में चले जाते हैं। बाज़ार ऊपर हो "
     "या नीचे, आप रुकते नहीं।"),
    # ---- Hinglish (romanized Hindi transcript, as Whisper writes many Indian reels)
    ("Paise bachane ke 5 tarike", "instagram", "hi-Latn",
     "A creator shares five everyday ways to save money: pay yourself first, a separate savings account, a 24-hour wait "
     "before buying, cooking at home, and tracking every expense for a month.",
     ["saving money", "budgeting", "personal finance"],
     ["Pay yourself first: move savings out on salary day.",
      "Wait 24 hours before any non-essential purchase.",
      "Track every expense for one month to see where money goes."],
     "Dosto, salary aate hi sabse pehle savings alag account mein daal do. Koi bhi cheez khareedne se pehle 24 ghante "
     "ruko. Ghar ka khana banao, bahar khana kam karo. Aur ek mahine tak har kharcha likho, aapko pata chalega paisa "
     "kahan ja raha hai."),
]


# (query, relevant titles). Phrased like real searches and Ask questions.
S = {  # sample-library titles, for readability below
    "hook": "The 3-second hook formula behind most viral reels",
    "pod": "How we got our first 1,000 users without ads | Zero Ad Budget, ep. 41",
    "whip": "One whip-pan transition that makes any clip look expensive",
    "splash": "120 fps to 24: buttery slow-motion splashes",
    "pasta": "The pasta-water trick restaurant cooks swear by",
    "zone2": "Zone 2: the boring workout that adds years",
    "reddit100": "Our first 100 users came from one Reddit comment",
    "ramp": "Speed ramps that land on the beat",
    "aiapp": "I shipped an app in a weekend with an AI pair programmer",
    "teal": "Teal and orange in three nodes",
    "octo": "Octopuses have three hearts, and one stops when they swim",
    "jcut": "J-cuts: the invisible edit pros use in every interview",
    "briefs": "Stop writing prompts. Write briefs.",
    "food": "Overhead food B-roll in four shots",
    "pgq": "Show HN: You probably don't need a queue. Postgres can do it",
    "sky": "Why the sky is blue (and sunsets aren't) in 60 seconds",
    "neon": "Neon night B-roll with a dragged shutter",
    "sqlite": "Show HN: I replaced a $40/month SaaS stack with one SQLite file",
    "twomin": "The 2-minute rule: why tiny habits beat big plans",
    "drone": "The drone reveal: fly back and up for parallax",
    "dark": "Dark mode isn't inverted colours: 4 rules designers miss",
    "r72": "The rule of 72: napkin maths for compounding",
    "shortcuts": "Screenshot: editor shortcuts that save an hour a week",
    "photo": "Screen recording: 3 edits that fix almost any phone photo",
    "watch": "How a mechanical watch keeps time with zero electronics",
    "invisible": "How do editors make cuts feel invisible?",
}

QUERIES = [
    # ---- English, about sample items
    ("how do I get my first users", [S["pod"], S["reddit100"], "पहले 100 ग्राहक कैसे पाएं",
                                     "Cold emails that landed our first B2B customers"]),
    ("that video about slow motion splashes", [S["splash"], "स्लो मोशन वीडियो कैसे शूट करें"]),
    ("why add starchy water to pasta sauce", [S["pasta"]]),
    ("what should the first 3 seconds of a reel do", [S["hook"], "रील का पहला 3 सेकंड: हुक कैसे लिखें"]),
    ("transition where the camera whips between two clips", [S["whip"]]),
    ("easy cardio that helps you live longer", [S["zone2"], "ज़ोन 2 कार्डियो क्या है और क्यों ज़रूरी है"]),
    ("syncing speed changes to music", [S["ramp"]]),
    ("building an app over a weekend with AI", [S["aiapp"]]),
    ("cinematic color grade look with teal shadows", [S["teal"]]),
    ("animal with three hearts", [S["octo"]]),
    ("audio starts before the video cut in interviews", [S["jcut"], "L-cuts in documentary interviews"]),
    ("give the AI context like you would a colleague", [S["briefs"]]),
    ("how to film food from above", [S["food"]]),
    ("use the database as a job queue instead of redis", [S["pgq"], "SKIP LOCKED: a job queue in Postgres"]),
    ("why are sunsets orange", [S["sky"]]),
    ("dreamy city lights footage at night", [S["neon"]]),
    ("replace expensive saas tools with sqlite", [S["sqlite"]]),
    ("start a habit by doing it for two minutes", [S["twomin"]]),
    ("drone shot that reveals the landscape", [S["drone"]]),
    ("dark theme design mistakes", [S["dark"]]),
    ("how long until my money doubles", [S["r72"], "चक्रवृद्धि ब्याज और 72 का नियम"]),
    ("keyboard shortcuts for my code editor", [S["shortcuts"], "Vim motions that save time in any editor"]),
    ("quick fixes for phone photos", [S["photo"]]),
    ("how does a watch work without a battery", [S["watch"]]),
    ("make edits that nobody notices", [S["invisible"], S["jcut"]]),
    ("the podcast where they tracked weekly active households", [S["pod"]]),
    ("what shutter speed for sharp water droplets", [S["splash"]]),
    ("one reddit comment brought 100 signups", [S["reddit100"]]),
    ("launch day spike but users didn't stick", [S["pod"], "Product Hunt launch postmortem: 2,000 upvotes, 30 real users"]),
    # ---- English, about the extra items (with near-neighbour distractors in the library)
    ("how much salt in pasta water", ["Salt your pasta water (and how much)"]),
    ("keep salad dressing from separating", ["Vinaigrette that doesn't split: mustard as an emulsifier"]),
    ("how do I know I'm in zone 2", ["Find your zone 2 heart rate with the talk test",
                                     "ज़ोन 2 कार्डियो क्या है और क्यों ज़रूरी है", S["zone2"]]),
    ("is HIIT better than slow cardio for losing fat", ["HIIT or zone 2 for fat loss?"]),
    ("car light streaks photo at night", ["Light trails: long exposure on a highway at night"]),
    ("is my phone's 240fps slow mo real", ["What 240 fps on your phone really means"]),
    ("cutting between two scenes with the same shape", ["Match cuts: connecting two scenes by shape"]),
    ("keep faces looking natural when color grading", ["Grading skin tones in DaVinci Resolve"]),
    ("my footage looks grey and washed out", ["LUTs explained: why your log footage looks flat"]),
    ("how do quartz watches work", ["How a quartz watch keeps time"]),
    ("why is the ocean blue", ["Why is the sea blue? Not just the reflected sky"]),
    ("how many hours a day should I sleep in on weekends", ["A fixed wake-up time beats sleeping in"]),
    ("should I pick stocks or buy an index fund", ["Index funds vs picking stocks"]),
    ("what is a good first price for my saas", ["Charge more than you think for your first SaaS"]),
    ("which fonts go well together", ["Pairing two fonts without a designer"]),
    ("lighting an interview with natural light", ["Interview lighting with one window"]),
    ("espresso tastes sour", ["Grind size and why your coffee tastes sour or bitter"]),
    ("tips to save money every month", ["Paise bachane ke 5 tarike", "An emergency fund: three to six months, kept boring"]),
    # ---- paraphrases with little or no word overlap (meaning has to do the work)
    ("how restaurants make sauce stick to noodles", [S["pasta"]]),
    ("a creature whose heart stops while it swims", [S["octo"]]),
    ("why does my coffee taste harsh", ["Grind size and why your coffee tastes sour or bitter"]),
    ("shooting from a bridge on a tripod after sunset", ["Light trails: long exposure on a highway at night"]),
    ("getting customers by emailing strangers", ["Cold emails that landed our first B2B customers"]),
    ("my product is too cheap", ["Charge more than you think for your first SaaS"]),
    ("sharing progress online to grow followers", ["Six months of building in public on X"]),
    ("a tiny crystal that vibrates thousands of times a second", ["How a quartz watch keeps time"]),
    ("why does monday morning feel like jet lag", ["A fixed wake-up time beats sleeping in"]),
    ("supplement that helps memory when you haven't slept", ["Creatine isn't just for muscles"]),
    ("several workers grabbing tasks without doing one twice", ["SKIP LOCKED: a job queue in Postgres", S["pgq"]]),
    ("make a new habit stick by tying it to coffee", ["Habit stacking: attach new habits to old ones"]),
    ("grey text that people can't read", ["Contrast ratios for readable text (WCAG)"]),
    # ---- Hindi queries (Devanagari)
    ("दर्शक तीन सेकंड में स्क्रॉल क्यों कर देते हैं", ["रील का पहला 3 सेकंड: हुक कैसे लिखें", S["hook"]]),
    ("हर महीने पाँच हज़ार रुपये कहाँ लगाएं", ["SIP क्या है: म्यूचुअल फंड में हर महीने निवेश"]),
    ("पैसा कितने साल में दोगुना होगा", ["चक्रवृद्धि ब्याज और 72 का नियम", S["r72"]]),
    ("रील की शुरुआत कैसे करें", ["रील का पहला 3 सेकंड: हुक कैसे लिखें", S["hook"]]),
    ("बिना विज्ञापन के ग्राहक कैसे मिलें", ["पहले 100 ग्राहक कैसे पाएं", S["pod"], S["reddit100"]]),
    ("म्यूचुअल फंड में हर महीने निवेश", ["SIP क्या है: म्यूचुअल फंड में हर महीने निवेश"]),
    ("धीमी कसरत जिसमें बात कर सकें", ["ज़ोन 2 कार्डियो क्या है और क्यों ज़रूरी है", S["zone2"],
                                     "Find your zone 2 heart rate with the talk test"]),
    ("पानी के छींटों का स्लो मोशन", ["स्लो मोशन वीडियो कैसे शूट करें", S["splash"]]),
    # ---- paraphrases that share few words with the answer, one of them also matching other saves by keyword
    ("acquiring early customers cheaply", [S["pod"], S["reddit100"], "पहले 100 ग्राहक कैसे पाएं",
                                           "Cold emails that landed our first B2B customers"]),
    ("cheap customer acquisition", [S["pod"], S["reddit100"], "पहले 100 ग्राहक कैसे पाएं",
                                    "Cold emails that landed our first B2B customers"]),
    # ---- English query, Hindi answer (cross-lingual)
    ("investing a fixed amount in mutual funds every month", ["SIP क्या है: म्यूचुअल फंड में हर महीने निवेश"]),
]

# Things the library has nothing on: the right answer is no results.
NO_ANSWER = [
    "how to change a bicycle tyre",
    "best hiking trails in patagonia",
    "kubernetes ingress controller setup",
    "how to knit a scarf",
    "visa requirements for japan",
    "मछली पकड़ने का सबसे अच्छा समय",
    # share a word with saves in the library, but are about something else (the keyword-floor case)
    "slow cooker chili recipe",
    "customer support ticketing software comparison",
    "pasta machine repair",
    "first aid for a sprained ankle",
]
