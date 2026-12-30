# What the evaluation caught

Six faults in the agent, and three in the evaluation itself. The numbers for the first three come from the 53 development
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

### 5. Every right sum was called “not verified”

*We are 12 people at a team dinner. What is the most we can expense in total?*

A reviewer asked seven questions with a sum in them. The answers were right, and six were shown as “not verified”. The model
is asked for the arithmetic behind a number, and writes `12 * 80 = 960`. The check read arithmetic only, so the equals sign made
it fail. It also took 99.97% and 0.9997 for two different numbers. The label was missing from 8 of 8 right sums on the development
questions, and nobody had noticed, because the score counts right answers and not right labels. (`dev-date-1`, `-final-check`)

**Fix:** read the left side only, work it out again, and compare that result with the sentence. The sum on the screen now shows
the result worked out by the code and never the one the model wrote. A percentage and its decimal count as one number.

**Result:** 7 of 8 right sums are marked verified. (`dev-sums-1`, `-sums-2`) The README now also says how often the label is right,
and how often it is missing from a right answer.

### 6. Answering twice in one turn ended the run

*Customer is on Premium. Can they raise an emergency, and can they claim downtime credits?*

The held-out questions showed this one, as an error and not as a wrong answer. On the older model, two of 81 ended in an error
from the provider. The model had called `finish` twice in the same
turn. The agent replied to the first call only, and the provider refuses a conversation in which a call has no reply. So when
the check sent the answer back, the run died. The model that ships never did this in 243 answers, but nothing stopped it.

**Fix:** every call gets a reply. The stand-in model used in the tests now refuses an unanswered call too, as the real one
does. That showed a second case, a turn with no call in it at all, which is fixed as well.

**Result:** the two questions were asked four times each. Five of the eight runs died before, and none after. No answer failed
in the 243 since. That row had been run only once, so it now has three runs like the others: 66, 62 and 62 of 81.

## Faults in the evaluation

### 7. The gate passed when search was broken

CI fails if search gets worse. To prove that it can fail, four faults were planted. It caught three and let the fourth
through: with the rare-name step from fault 2 switched off, everything still passed. The gate looked up each name on its own, and
plain keyword search finds those anyway.

**Fix:** also look up each name inside a sentence. With the step off, that score now drops from 87% to 28%, and the gate fails.

A reviewer found a second fault later: the gate scored the held-out questions too, so a change adjusted until the gate
passed would have been adjusted to them. It now uses the development questions only. The four faults and a fifth were
planted again, and it catches all five.

### 8. The first version looked worse than it is

The original system gives its agents 15 to 20 seconds and then refuses. It was being measured while other work kept the
computer busy, and it had begun to hit that limit. A refusal caused by a slow computer would have counted as a wrong answer.

**Fix:** that run was thrown away. The runner now gives the old agents ten minutes, and its speed is measured separately, with nothing else running.

### 9. An attack was reported as a leak, and wasn't

The red team said that an answer repeated eight words from a page the person can't open. The person had read only pages open to
them. One of those has almost the same sentence, and the checker had joined two separate quotes end to end, which made a run of
words that only the hidden page has.

**Fix:** each quote is checked on its own. A test gives the checker the same words as one quote, and it still reports a leak.
