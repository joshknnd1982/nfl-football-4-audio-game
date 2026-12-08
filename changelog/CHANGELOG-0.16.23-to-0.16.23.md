# Changelog, versions 0.16.23 to 0.16.23

The older versions of [CHANGELOG.md](../CHANGELOG.md), moved here whole when it grew too long to read in one piece; the newest versions, how to report a bug and where your files are, are in that file.

## 0.16.23 (2026-11-09, test build)

One change from a tester's GitHub issue: a time out pressed while the holder or punter says "hike" is called before the kick. Everything of 0.16.22 and earlier below is still to be tested too.

### A time out while the holder says "hike" ices the kicker
From a tester's report (GitHub issue 11): "I tried to call a timeout before the kicker kicked a Field goal. It wasn't granted." His problem report showed T pressed while the holder was still saying "hike". The game had already counted the kick as snapped at the start of that word, so it kept the time out for after the play: the field goal was good, and the time out was used up before the kick-off. Now the holder's or punter's "hike" still belongs to the snap count: T while it is said stops it at once, the time out is called, the kick is not made and the play menu comes again. This works the same for a field goal, a punt and the kick after a touchdown. Once "hike" has been said the kick is live, and a T then is kept for the end of the play, as before. A play from scrimmage is unchanged: it is live from the quarterback's "Hike!", where the snap sound starts.

**How to test:** with the N. F. L. rules, play defense until the other team lines up for a field goal (the announcer names the kicker and the holder). Listen to the holder's count, "hut 1, hut 2, hut ... hike", and press T right as you hear "hike". You should hear the word cut off, "time out called by" your team, the time outs you have left, and then your defense menu again; the kick is tried again after your time out. Press T a moment later, during "the snap is good": the kick goes on, and the time out comes after the play, as before. F6 (in its list of keys) and the README's Keys section now say that T works until the holder or punter has said hike.
**Tell us:** whether pressing T at "hike" now feels like icing the kicker, and whether there is any moment before a kick when T still does not work.
