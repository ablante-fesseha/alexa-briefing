// Cloudflare Worker that serves the "Morning Coach" Alexa skill.
// It ticks boxes on today's "Check-off YYYY-MM-DD" issue in the alexa-briefing repo.
// Secrets (set in Cloudflare, never in this file): GITHUB_TOKEN, SKILL_ID.
const REPO = "ablante-fesseha/alexa-briefing";
const LABELS = { main: "Main task", secondary: "If you have time", habit: "Health and spirit" };
const SPOKEN = { main: "main task", secondary: "extra task", habit: "health and spirit task" };

function today() {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York" }).format(new Date());
}

function say(text, end = true) {
  return new Response(JSON.stringify({
    version: "1.0",
    response: {
      outputSpeech: { type: "PlainText", text },
      shouldEndSession: end,
      ...(end ? {} : { reprompt: { outputSpeech: { type: "PlainText", text: "You can say, I finished my main task." } } }),
    },
  }), { headers: { "Content-Type": "application/json" } });
}

async function gh(env, method, path, body) {
  const r = await fetch("https://api.github.com" + path, {
    method,
    headers: {
      Authorization: `Bearer ${env.GITHUB_TOKEN}`,
      Accept: "application/vnd.github+json",
      "User-Agent": "morning-coach",
      ...(body ? { "Content-Type": "application/json" } : {}),
    },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!r.ok) throw new Error(`GitHub ${r.status}`);
  return r.json();
}

async function todaysIssue(env) {
  const title = `Check-off ${today()}`;
  const list = await gh(env, "GET", `/repos/${REPO}/issues?labels=daily-checkoff&state=open&per_page=20`);
  return list.find((i) => i.title === title);
}

function isDone(body, key) {
  return new RegExp(`- \\[[xX]\\] \\*\\*${LABELS[key]}`).test(body);
}

function tick(body, key) {
  return body.replace(new RegExp(`- \\[ \\] \\*\\*${LABELS[key]}`), `- [x] **${LABELS[key]}`);
}

function left(body) {
  return Object.keys(LABELS).filter((k) => body.includes(`**${LABELS[k]}`) && !isDone(body, k));
}

function leftSentence(body) {
  const rest = left(body);
  if (!rest.length) return "That's everything for today. Great work.";
  return "Still open: your " + rest.map((k) => SPOKEN[k]).join(" and your ") + ".";
}

async function handle(env, req) {
  const appId = req.session?.application?.applicationId || req.context?.System?.application?.applicationId;
  if (env.SKILL_ID && appId !== env.SKILL_ID) return new Response("forbidden", { status: 403 });

  const type = req.request?.type;
  if (type === "SessionEndedRequest") return say("", true);
  if (type === "LaunchRequest") return say("Hi. What did you finish? You can say, I finished my main task.", false);

  const intent = req.request?.intent?.name;
  if (["AMAZON.StopIntent", "AMAZON.CancelIntent"].includes(intent)) return say("Okay.");
  if (intent === "AMAZON.HelpIntent") return say("Tell me what you finished: your main task, your extra task, or your health task. Or ask, what's left.", false);

  const issue = await todaysIssue(env);
  if (!issue) return say("I can't find today's checklist yet. It's created with your morning briefing, so try again a bit later.");

  if (intent === "StatusIntent") {
    const done = Object.keys(LABELS).filter((k) => isDone(issue.body, k));
    const intro = done.length ? `So far you've finished your ${done.map((k) => SPOKEN[k]).join(" and your ")}. ` : "Nothing checked off yet today. ";
    return say(intro + leftSentence(issue.body));
  }

  let keys = [];
  if (intent === "AllDoneIntent") keys = Object.keys(LABELS);
  if (intent === "CompleteIntent") {
    const res = req.request.intent.slots?.item?.resolutions?.resolutionsPerAuthority?.[0];
    const id = res?.status?.code === "ER_SUCCESS_MATCH" ? res.values[0].value.id : null;
    if (!id) return say("Which one did you finish: your main task, your extra task, or your health task?", false);
    keys = [id];
  }
  if (!keys.length) return say("Sorry, I didn't catch that. You can say, I finished my main task.", false);

  let body = issue.body;
  for (const k of keys) body = tick(body, k);
  if (body !== issue.body) await gh(env, "PATCH", `/repos/${REPO}/issues/${issue.number}`, { body });
  const what = keys.length > 1 ? "everything" : `your ${SPOKEN[keys[0]]}`;
  return say(`Nice. I checked off ${what}. ${leftSentence(body)}`);
}

export default {
  async fetch(request, env) {
    if (request.method !== "POST") return new Response("Morning Coach is running.");
    try {
      return await handle(env, await request.json());
    } catch (e) {
      return say("Sorry, I couldn't reach your checklist right now. Try again in a minute.");
    }
  },
};
