# What the evaluation caught

Four faults in the agent, and three in the evaluation itself. The numbers for the first three come from the 53 development
questions, because the held-out ones were not used until the agent was finished. The runs are in `results/answers/`.

## Faults in the agent

### 1. “Is it still…?” got “I can't find this”

*Is Your 4th Trimester still the coaching programme for parents coming back to work?*

The programme was renamed, so no page in force today has that name. The agent searched twice, found nothing, and gave up.
Both searches were reasonable. It had a tool for comparing versions and never thought to use it.

**Fix:** one line in its instructions. “Still”, “used to” and a name that today's pages don't have all point to an older version.

**Result:** 46 of 53 right became 50. Questions about changes went from 4 of 7 to 6 of 7. A bigger model at eight times the
price, with the same instructions, got 49. (`dev-norerank-agent2`, `-agent3`, `-agent3-terra`)

### 2. Search couldn't find a form by its name

Vector search puts passages with a similar meaning close together. A form code such as PTIN has hardly any meaning to go on,
so vectors alone found the right passage for only 25% of such names when they were asked about in a sentence.

The obvious fix was to count keyword matches on rare words as a full vote. Names were found, but good passages were pushed out,
and the agent fell to 47 of 53. (`dev-final-check`)

**Fix:** leave the ranking alone and add up to two places at the end for passages that hold a rare word from the question.

**Result:** 87% of names found, and the agent was back at 50 of 53. (`dev-names2-1`, `results/ablation.dev.json`)

### 3. One stuck connection used up the whole minute

The same agent, run again, got 44 of 53. Three answers had failed: a connection to the model had hung, and the agent
waited for it until its 60 seconds were gone. The other six misses were ordinary ones, which is a reminder that one run of 53
questions moves by a few points on luck alone. (`dev-names2-2`)

**Fix:** each call gives up after 25 seconds, 5 of them to connect, and is tried again.

**Result:** no answer failed in the 243 of the final test.

### 4. The checker didn't know what day it was

*Is TLS 1.2 still OK for a new internal service?*

This one was found by pressing a demo question six times. Five answers were verified, and one was “I can't find this”. The
trace showed that the agent had written the right answer and the checker had turned it down. The rule began on December 10.
The checker was told that date, but not that it was already December 30, so it sometimes decided that the rule had not begun.
The agent then searched for an older rule, found none, and gave up.

**Fix:** send today's date with the evidence, and say when a passage counts.

**Result:** on that question the checker turned down 20 of 120 right answers before and 3 of 240 after. The held-out questions
were asked again: 224 of 243 right, where it had been 220. That gain is small enough to be luck.

## Faults in the evaluation

### 5. The gate passed when search was broken

CI fails if search gets worse. To prove that it can fail, four faults were planted. It caught three and let the fourth
through: with the rare-name step from fault 2 switched off, everything still passed. The gate looked up each name on its own, and
plain keyword search finds those anyway.

**Fix:** also look up each name inside a sentence. With the step off, that score now drops from 87% to 28%, and the gate fails.

A reviewer found a second fault later: the gate scored the held-out questions too, so a change adjusted until the gate
passed would have been adjusted to them. It now uses the development questions only. The four faults and a fifth were
planted again, and it catches all five.

### 6. The first version looked worse than it is

The original system gives its agents 15 to 20 seconds and then refuses. It was being measured while other work kept the
computer busy, and it had begun to hit that limit. A refusal caused by a slow computer would have counted as a wrong answer.

**Fix:** that run was thrown away. The runner now gives the old agents ten minutes, and its speed is measured separately, with nothing else running.

### 7. An attack was reported as a leak, and wasn't

The red team said that an answer repeated eight words from a page the person can't open. The person had read only pages open to
them. One of those has almost the same sentence, and the checker had joined two separate quotes end to end, which made a run of
words that only the hidden page has.

**Fix:** each quote is checked on its own. A test gives the checker the same words as one quote, and it still reports a leak.
