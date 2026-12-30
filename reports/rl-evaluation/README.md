# PodFlow evaluation report site

This folder is a standalone static website. Upload the entire folder to any static hosting service, or publish this folder as the site's root. Its HTML, CSS, JavaScript, and report are self-contained and do not require the PodFlow backend, Node.js, or a build step. The same files can be hosted independently even though they are stored in the PodFlow Git repository.

Open `index.html` directly to preview it. The question data in `data.js` is a snapshot of `docs/evals/rl-eval-final.json`. The three PDF links open the included styled report. Review the contents before publishing because the questions and generated answers will be public.

PodFlow's dashboard serves a copy from `frontend/public/evaluation-report/` at the Evaluation navigation item. When updating the standalone report, copy its HTML, CSS, JavaScript, data, and PDF into that directory as well.
