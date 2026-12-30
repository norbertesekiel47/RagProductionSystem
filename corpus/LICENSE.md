# Licence of the handbook text

The MIT licence in the root of this repository covers the code. It does not cover the text in
`corpus/pages/`.

**Source.** The pages come from the [GitLab Handbook](https://handbook.gitlab.com/), © GitLab. They were
taken from the public repository
[gitlab-com/content-sites/handbook](https://gitlab.com/gitlab-com/content-sites/handbook), most of them at
commit `3648f36ca0cbccf725678428a8d1e6a5fb123053`. Older versions of a page come from earlier commits.
`manifest.json` lists the exact commit and address of every file.

**Licence.** The footer of each handbook page names
[Creative Commons Attribution-ShareAlike 4.0 International](https://creativecommons.org/licenses/by-sa/4.0/)
(CC BY-SA 4.0). The changed copies here are shared under the same licence. So are the sentences quoted from
them in `evals/`. If you share these pages, changed or not, name GitLab as the source, say what you changed
and keep this licence.

**What was changed.** `build.py` makes every change.

- Front matter, comments, Hugo shortcodes, scripts, styles and HTML tags were removed. The text between
  ordinary tags stays.
- Images were removed. Links were reduced to their text.
- Heading anchors and bold and italic marks were removed. HTML entities became the characters they stand for.
- The file name holds the date of the page's last change at that commit. 16 pages are here in an older
  version as well as the newer one, so questions about changes over time can be tested.

**What GitLab did not write.** The access groups in `sources.tsv` and `manifest.json` (`everyone`, `people`,
`finance`, `engineering`, `security`, `support`) were assigned by this project, to have something to test
access control on. They are not GitLab's. Every one of these pages is public.

This project is not affiliated with GitLab and GitLab has not endorsed it.
