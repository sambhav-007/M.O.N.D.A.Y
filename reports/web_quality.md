# Web evidence review

On 2027-01-02 the project fetched evidence for 12 public questions through the same research function as `/web`. All 12 results came from the English Wikipedia fallback. This is a small development set used during tuning. It cannot establish general accuracy or performance on other search providers.

| Measure | Result |
| --- | --- |
| Questions returning readable evidence | 12/12 |
| Answers directly recoverable from the displayed evidence | 8/12 |
| Citations directly supporting the requested fact | 8/12 |
| Primary or issuing authority sources | 0/12 |
| Citations with a known publication date | 0/12 |
| Citations confirmed to be within 365 days | 0/12 |
| Questions with independent corroboration | 0/12 |

The review counted an answer only when the displayed excerpt contained the requested fact. An incomplete excerpt or abstention failed this measure. No separate generated answer was scored. For recency questions, a dated source identifying the current release was required. Missing dates leave actual age unknown.

| Question topic | Retrieved page | Direct support |
| --- | --- | --- |
| Japan’s capital | [Capital of Japan](https://en.wikipedia.org/wiki/Capital_of_Japan) | Yes |
| Machu Picchu’s country | [Machu Picchu](https://en.wikipedia.org/wiki/Machu_Picchu) | Yes |
| Author of Pride and Prejudice | [Pride and Prejudice](https://en.wikipedia.org/wiki/Pride_and_Prejudice) | Yes |
| Closest planet to the Sun | [Mercury](https://en.wikipedia.org/wiki/Mercury_(planet)) | Yes |
| Chemical symbol Fe | [Iron](https://en.wikipedia.org/wiki/Iron) | Yes |
| Inventor of the Web | [World Wide Web](https://en.wikipedia.org/wiki/World_Wide_Web) | Yes |
| Date of the Moon landing | [Apollo 11](https://en.wikipedia.org/wiki/Apollo_11) | No. Mission dates alone were insufficient. |
| Unit of electric current | [Electric current](https://en.wikipedia.org/wiki/Electric_current) | Yes |
| Meaning of HTML | [HTML](https://en.wikipedia.org/wiki/HTML) | Yes |
| Smallest prime | [Prime number](https://en.wikipedia.org/wiki/Prime_number) | No. A definition alone was insufficient. |
| Latest stable Python release | [Python](https://en.wikipedia.org/wiki/Python_(programming_language)) | No. Missing current patch and date. |
| Most recent Firefox release | [Firefox version history](https://en.wikipedia.org/wiki/Firefox_version_history) | No. Historical context only. |

## Repeat the review

Run `python -m reports.web_quality --collect review.json` from the checkout. It sends the public questions to the configured providers. Save a copy, mark each response’s `correct` and each citation’s `supports` and `authoritative` fields as true or false, then run `python -m reports.web_quality --score review.json`. The scorer refuses incomplete citation marks and changes in case order. Search results and excerpts can change. Future evaluations should use held-out questions and independent reviewers.
