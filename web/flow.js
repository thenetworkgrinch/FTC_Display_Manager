// The run of an event day, with what to put on the audience displays when
// (from the FTC Live Setup Guide v26-27.1, Appendix I: Audience Displays).
//   mode:   the switcher mode the phase sets (auto / hold / lunch)
//   scene:  scene to put on air when the phase starts: "primary", "standby",
//           or null to leave it to the triggers
//   quick:  scene buttons shown on the phase card ("events" = every event's scene)
// Edit freely; the control panel reloads this file.
window.FLOW = [
  {
    id: "doors", name: "Doors open & inspection", time: "Morning",
    mode: "auto", scene: "primary", quick: ["primary", "standby"],
    show: [
      "Inspection Status (if inspection tracking/schedule is set up): Match Control → Video Switch",
      "Sponsors: present the program sponsor and local sponsors",
      "Safety/Security: how to report issues",
      "Wi-Fi Message: ask teams to turn off Wi-Fi",
    ],
    does: "Auto. A video on any event's display switches OBS to that display (the primary event's goes to the Primary Audience Display). Inspection Status on the primary event's display switches to the Primary Audience Display. If only one event's display is on Inspection Status, OBS shows it; if both are, OBS alternates between them every 3 minutes (see Timing).",
  },
  {
    id: "opening", name: "Opening ceremony", time: "Before matches",
    mode: "auto", scene: "primary", quick: ["primary"],
    show: [
      "FIRST videos (download them first: Match Control → Video Switch → Videos)",
      "Sponsors",
      "Safety/Security and Wi-Fi Message",
      "Online Results: shown at the beginning and the end of the event",
      "Audience Key: explains the game phases and scoring",
    ],
    does: "Auto. Showing or playing a video on any event's display switches OBS to that display (the primary event's goes to the Primary Audience Display).",
  },
  {
    id: "practice", name: "Practice matches", time: "Optional",
    mode: "auto", scene: null, quick: ["events"],
    show: [
      "Load Next Match → Show Preview → (scorers submit pre-match) → Show Match → Start Match → Commit & Post",
      "When practice is over, press \"Advance to Quals\". Don't run quals while in Practice or Test matches",
    ],
    does: "Auto. Each event's match triggers switch to that event's scene, and the scene is locked while a match runs.",
  },
  {
    id: "quals1", name: "Qualifications (morning)", time: "Match block 1",
    mode: "auto", scene: null, quick: ["events"],
    show: [
      "Same match flow. Match Results appear after Commit & Post",
      "Timeout screens show between matches",
      "\"Ranks and Results\" in Video Switch shows rankings on the audience display",
    ],
    does: "Auto. Scene locked to the running match until its timer ends or it is aborted.",
  },
  {
    id: "lunch", name: "Lunch", time: "Break",
    mode: "lunch", scene: null, quick: ["events"],
    show: [
      "At the start of lunch: Wi-Fi Message (the guide asks for it at lunch) and Safety/Security",
      "Then rankings on each event: Match Control → Video Switch → \"Ranks and Results\"",
      "Load the first afternoon match whenever you like; loading doesn't end lunch",
    ],
    does: "Lunch. Switches between each event's FTC Live display every 3 minutes (see Timing), and triggers are ignored. Switching returns to auto on the \"Ends lunch\" triggers (default Show Match / Match Start).",
  },
  {
    id: "quals2", name: "Qualifications (afternoon)", time: "Match block 2",
    mode: "auto", scene: null, quick: ["events"],
    show: ["Same match flow as the morning"],
    does: "Auto.",
  },
  {
    id: "alliance", name: "Alliance selection", time: "After quals",
    mode: "auto", scene: null, quick: ["events"],
    show: [
      "Check all teams are ready",
      "Press \"Set Audience Display\" (Alliance Selection tab or Video Switch) so the displays show Alliance Selection",
      "The screen updates as picks are entered. Then Generate Matches and set the playoff start time",
    ],
    does: "Auto. Put the event's scene on air with the buttons here if a trigger didn't already.",
  },
  {
    id: "playoffs", name: "Playoffs", time: "",
    mode: "auto", scene: null, quick: ["events", "primary"],
    show: [
      "Playoff Preview and Bracket screens show the alliances' progress",
      "Cycle time 6 min; T406 break 8 min",
      "Don't press Show Match until ready: the match start timer disappears",
      "There are three 15-minute awards breaks during playoffs. Use the Awards break step",
    ],
    does: "Auto.",
  },
  {
    id: "awardsbreak", name: "Awards break (during playoffs)", time: "3 × 15 min",
    mode: "hold", scene: "primary", quick: ["primary"],
    show: [
      "Match Control → Present Awards shows which awards go in this break",
      "Show the award unfilled while the emcee introduces it, then filled for the winner",
      "Go back to the Playoffs step after the break",
    ],
    does: "Hold on the Primary Audience Display. Nothing switches automatically.",
  },
  {
    id: "closing", name: "Closing ceremony", time: "End",
    mode: "hold", scene: "primary", quick: ["primary"],
    show: [
      "Remaining awards (Present Awards)",
      "Advancement: verify the advancement order with the Event Director first",
      "Online Results",
    ],
    does: "Hold on the Primary Audience Display.",
  },
  {
    id: "done", name: "Event over", time: "",
    mode: "hold", scene: "standby", quick: ["standby", "primary"],
    show: ["Thank sponsors and volunteers"],
    does: "Hold on Standby.",
  },
];
