// Asks the app for new values of the heat test, and changes only the bar. So the focus stays where it is.
// The app builds the bar. This script knows no limit and decides nothing.
const HEAT = { everyMs: 5000, longestMs: 4000, mostMissed: 3, gone: "The app does not answer. Type the start command again.", seen: "heat lines",
  readAfterMs: 1000 };

// Two texts are the same warning if only their numbers differ.
function kindOf(line) {
  return line.textContent.replace(/[0-9]+/g, "");
}

// The lines that the last page of this tab showed. A browser that keeps nothing reads a line out on each page.
function seenBefore() {
  try {
    return JSON.parse(sessionStorage.getItem(HEAT.seen)) || [];
  } catch {
    return [];
  }
}

// Each new line is read out once, also if it was already there when this page opened.
function readOut(bar, lines, before) {
  const isNew = lines.filter((line) => !before.includes(kindOf(line)));
  bar.querySelector("[role=status]").textContent = isNew.map((line) => line.textContent).join(" ");
  try {
    sessionStorage.setItem(HEAT.seen, JSON.stringify(lines.map(kindOf)));
  } catch {
    // the next page reads them out again
  }
}

function showLines(bar, lines) {
  const box = bar.querySelector(".lines");
  readOut(bar, lines, Array.from(box.children, kindOf));
  box.replaceChildren(...lines);
}

function showBar(bar, next) {
  bar.className = next.className;
  bar.toggleAttribute("data-runs", next.hasAttribute("data-runs"));
  showLines(bar, Array.from(next.querySelector(".lines").children));
  bar.querySelector(".values").replaceChildren(...next.querySelector(".values").childNodes);
  const control = bar.querySelector(".control");
  const other = next.querySelector(".control");
  if (control.textContent === other.textContent) {
    return;     // the same button stays, with the time of its page
  }
  const hadFocus = control.contains(document.activeElement);
  control.replaceChildren(...other.childNodes);
  if (hadFocus) {
    (control.querySelector("a, button") || document.querySelector("h1")).focus();
  }
}

function showGone(bar) {
  const line = document.createElement("p");
  line.textContent = HEAT.gone;
  bar.className = "heat warning";
  showLines(bar, [line]);
  bar.querySelector(".values").replaceChildren();
}

async function askForBar(address) {
  const answer = await fetch(address, { cache: "no-store", signal: AbortSignal.timeout(HEAT.longestMs) });
  if (!answer.ok) {
    throw new Error("no answer");
  }
  return new DOMParser().parseFromString(await answer.text(), "text/html").querySelector(".heat");
}

function watch(bar) {
  const { opens, page, changes, bar: address } = bar.dataset;
  let missed = 0;
  setTimeout(() => readOut(bar, Array.from(bar.querySelector(".lines").children), seenBefore()), HEAT.readAfterMs);     // after the heading
  setInterval(async () => {
    if (!bar.hasAttribute("data-runs") && opens !== "at each change" && missed === 0) {
      return;
    }
    try {
      const next = await askForBar(address);
      missed = 0;
      if (!next) {
        return;     // the parts are read now, so there are no new values
      }
      const ended = opens === "at the end" && !next.hasAttribute("data-runs");
      if (ended || opens === "at each change" && next.dataset.changes !== changes) {
        location.replace(page);
        return;
      }
      showBar(bar, next);
    } catch {
      missed += 1;
      if (missed >= HEAT.mostMissed) {
        showGone(bar);
      }
    }
  }, HEAT.everyMs);
}

document.querySelectorAll(".heat").forEach(watch);
