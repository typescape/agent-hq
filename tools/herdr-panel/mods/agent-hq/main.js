// The company panel, in one column: the lead, a founder's decisions with a button to act on each, each
// brief with its tasks, pull requests and roles, and problems. The dot by "Lead" is green while the lead
// is running and red when it is not. Every other dot uses Herdr's own colours for an agent's state.
// It reads the file the lead's tool keeps up to date, and Herdr's own list of agents for live status.
import { View, div } from "gpui-kit";
import { v_flex, h_flex } from "gpui-base";
import { agents, checking, exec, home, readTextFile, run, spaces, theme, window } from "herdr";

const EMPTY = { written_at: null, waiting: [], briefs: [], attention: [] };
const STALE_AFTER_MS = 90000;
const CHOICES = {
  approve: { label: "Approve", done: "Approved. The lead is picking it up." },
  reject: { label: "Reject", done: "Rejected. The lead is closing it." },
  keep: { label: "Keep", done: "Kept. The roles go on with it." },
};

export default class CompanyPanel extends View {
  init(_given, cx) {
    this.state = EMPTY;
    this.raw = "";
    this.problem = "";
    this.folder = `${home()}/.agent-hq`;
    this.confirming = null;
    this.sent = {};
    if (checking()) return;
    cx.timer.every(2000, (cx) => this.refresh(cx));
    cx.timer.every(30000, (cx) => cx.notify());
    this.refresh(cx);
  }

  refresh(cx) {
    const shown = window();
    if (shown && !shown.visible) return;
    cx.spawn(async (cx) => {
      let text = null;
      try {
        text = await readTextFile(`${this.folder}/state.json`);
      } catch (error) {
        text = null;
      }
      if (text === null || text === this.raw) return;
      try {
        this.state = { ...EMPTY, ...JSON.parse(text) };
        this.raw = text;
        this.problem = "";
      } catch (error) {
        this.problem = "The lead's state file could not be read.";
      }
      cx.notify();
    });
  }

  open(url) {
    if (!url) return;
    exec(window()?.platform === "macos" ? "open" : "xdg-open", [url]).catch(() => {});
  }

  agentFor(space, role) {
    const list = agents();
    return list.find((a) => a.tab === role.terminal) ?? list.find((a) => a.space === space && a.tab_name === role.role) ?? null;
  }

  show(space, role) {
    const agent = this.agentFor(space, role);
    if (agent) run("pane.focus", { pane: agent.pane });
    else if (spaces().some((s) => s.id === space)) run("space.select", { id: space });
  }

  checkNow() {
    exec("touch", [`${this.folder}/check-now`]).catch(() => {});
  }

  // A decision on GitHub is the founder's own comment, such as "/approve", posted with the gh sign-in of whoever sits at this machine.
  // A decision on a Linear item is left as a file the lead carries out.
  choose(item, choice, key, cx) {
    const words = CHOICES[choice];
    if (!words) return;
    if (this.confirming !== `${key}:${choice}`) {
      this.confirming = `${key}:${choice}`;
      cx.notify();
      return;
    }
    this.confirming = null;
    this.sent[key] = "Sending your decision…";
    cx.notify();
    cx.spawn(async (cx) => {
      try {
        const linear = /^linear-[A-Za-z0-9]+-[0-9]+$/.test(item.decision ?? "");
        const done = linear
          ? await exec("touch", [`${this.folder}/decisions/${item.decision}.${choice}`])
          : await exec("gh", ["api", "-X", "POST", `repos/${item.repo}/issues/${item.number}/comments`, "-f", `body=/${choice}`]);
        this.sent[key] = done.code === 0 ? words.done : `Could not ${choice}: ${(done.stderr || done.stdout || "the command failed").split("\n")[0]}`;
      } catch (error) {
        this.sent[key] = `Could not ${choice}: ${String(error).split("\n")[0]}`;
      }
      this.checkNow();
      cx.notify();
    });
  }

  render() {
    const t = theme();
    const s = this.state;
    const color = { working: t.working, blocked: t.blocked, done: t.done, idle: t.idle ?? t.dim, asleep: t.dim };
    const dot = (status) => div().size(7).flex_none().rounded(4).bg(color[status] ?? t.dim);
    const heading = (text, count) =>
      h_flex().px(12).pt(14).pb(4).gap(6).items_center().text_size(11).font_semibold().text_color(t.dim)
        .child(text)
        .when(count > 0, (el) => el.child(div().text_color(t.muted).child(String(count))));
    const none = (text) => div().px(12).pt(2).pb(2).text_color(t.dim).child(text);
    const row = (id) => h_flex().id(id).px(12).pt(3).pb(3).gap(8).items_center().cursor_pointer().hover((e) => e.bg(t.hover));
    const button = (id, text, strong, act) =>
      div().id(id).flex_none().px(9).pt(3).pb(3).rounded(5).text_size(11.5).cursor_pointer()
        .bg(strong ? t.solid : t.raised).text_color(strong ? t.solid_foreground : t.foreground)
        .on_click((_event, cx) => act(cx)).child(text);

    const age = s.written_at ? Date.now() - Date.parse(s.written_at) : null;
    const running = age !== null && age < STALE_AFTER_MS;
    const top = h_flex().px(12).pt(10).pb(6).gap(8).items_center()
      .child(div().size(7).flex_none().rounded(4).bg(running ? t.done : t.blocked))
      .child(div().flex_none().font_semibold().child("Lead"))
      .child(div().flex_1().min_w(0).truncate().text_size(11).text_color(running ? t.dim : t.blocked).child(running ? "" : "not running"))
      .child(div().id("check-now").flex_none().px(7).pt(2).pb(2).rounded(5).text_size(11).text_color(t.muted).cursor_pointer()
        .hover((e) => e.bg(t.hover)).on_click(() => this.checkNow()).child("Check now"));

    const briefs = s.briefs.map((b, i) => {
      const roles = b.roles.map((r, j) => {
        const agent = this.agentFor(b.space, r);
        const status = agent ? agent.status : r.state;
        const doing = r.live ? `${r.routine} · ${r.minutes} min` : agent ? "idle" : "asleep";
        return row(`role-${i}-${j}`).pl(24).on_click(() => this.show(b.space, r))
          .child(dot(status))
          .child(div().flex_1().min_w(0).truncate().text_color(r.live ? t.foreground : t.muted).child(r.role))
          .child(div().flex_none().text_size(11).text_color(status === "blocked" ? t.blocked : t.dim).child(status === "blocked" ? "needs you" : doing));
      });
      const parts = b.parts.map((p, j) =>
        row(`part-${i}-${j}`).pl(24).on_click(() => this.open(p.url))
          .child(div().flex_1().min_w(0).truncate().text_size(11).text_color(t.muted).child(`${p.short} · ${p.stage}`)));
      return v_flex().pb(6)
        .child(row(`brief-${i}`).on_click(() => this.open(b.url))
          .child(v_flex().flex_1().min_w(0)
            .child(div().truncate().font_semibold().child(b.title))
            .child(div().truncate().text_size(11).text_color(t.muted).child(`${b.short} · ${b.stage}`)))
          .when(b.waits > 0, (el) => el.child(div().flex_none().font_semibold().text_color(t.blocked).child("!"))))
        .children(parts)
        .children(roles);
    });

    const waiting = s.waiting.map((w, i) => {
      const key = `${w.repo ?? w.decision ?? ""}#${w.number ?? ""}:${w.what}`;
      const said = this.sent[key];
      const choices = (w.choices ?? (w.command ? [w.command] : [])).filter((c) => CHOICES[c]);
      const act = choices.length
        ? h_flex().gap(6).children(choices.map((c) => {
          const sure = this.confirming === `${key}:${c}`;
          return button(`choice-${i}-${c}`, sure ? `Confirm ${CHOICES[c].label.toLowerCase()}` : CHOICES[c].label, sure, (cx) => this.choose(w, c, key, cx));
        }))
        : w.terminal
          ? button(`goto-${i}`, "Go to tab", false, () => this.show(w.space, { terminal: w.terminal, role: w.role }))
          : button(`open-${i}`, "Open in GitHub", false, () => this.open(w.url));
      return v_flex().px(12).pt(8).pb(8).gap(6)
        .child(h_flex().id(`wait-${i}`).gap(8).items_center().cursor_pointer().on_click(() => this.open(w.url))
          .child(dot("blocked"))
          .child(div().flex_1().min_w(0).truncate().font_semibold().child(w.title)))
        .child(div().text_size(11.5).text_color(t.muted).child(w.what))
        .child(said ? div().text_size(11.5).text_color(said.startsWith("Could not") ? t.blocked : t.muted).child(said) : h_flex().child(act));
    });

    const attention = s.attention.map((a, i) =>
      row(`att-${i}`).on_click(() => this.open(a.url))
        .child(dot("blocked"))
        .child(v_flex().flex_1().min_w(0)
          .child(div().truncate().child(`${a.role} · ${a.short}`))
          .child(div().truncate().text_size(11).text_color(t.blocked).child(a.what))
          .when(Boolean(a.note), (el) => el.child(div().text_size(11).text_color(t.muted).child(`The lead: ${a.note}`)))));

    const rows = [
      top,
      ...(this.problem ? [none(this.problem)] : []),
      heading("YOUR DECISIONS", s.waiting.length),
      ...(waiting.length ? waiting : [none("Nothing needs a decision from you.")]),
      heading("BRIEFS", s.briefs.length),
      ...(briefs.length ? briefs : [none(s.written_at ? "No open briefs." : "The lead has not written its state yet.")]),
      heading("PROBLEMS", s.attention.length),
      ...(attention.length ? attention : [none("Nothing has gone wrong.")]),
    ];
    return v_flex().id("company-panel").size_full().bg(t.chrome).text_size(12.5).text_color(t.foreground)
      .overflow_y_scrollbar().mode("hover").children(rows);
  }
}
