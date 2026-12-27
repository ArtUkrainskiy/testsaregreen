// Optional editorial copy. New incidents also work with just their lab.yaml.
const tickets = {
  "incidents/01-slow-gateway": {
    area: "Dependency failures",
    title: "Why is a profile waiting for a push?",
    symptom:
      "The push provider slows down. Users can’t even open a profile. CPU usage barely moves. Find what the two requests share.",
    goal: "Keep reads and writes under one second while pushes take three. Deliver each push once, even after a provider outage or process restart.",
    art: "frozen",
  },
  "incidents/02-wrong-counters": {
    area: "Transactions and retries",
    title: "17 likes. 62 people liked this.",
    symptom:
      "In one run, two servers handled 619 requests without a single error. Then we compared the counter with the list. Can you catch the race?",
    goal: "Make 16 simultaneous copies of the same like count once. Repair the mismatches that were already there.",
    art: "crowd",
  },
  "incidents/03-slow-feed": {
    area: "Performance",
    title: "Fast on staging. Slow on Monday.",
    symptom:
      "The feed slows down after a release. With 800,000 posts, even readers who follow nobody have to wait. Measure how much work it takes to return an empty page.",
    goal: "Serve 40 feeds and 20 profiles per second with p95 below 500 ms and no errors. Keep the new visibility rules intact.",
    art: "server",
  },
  "incidents/04-stopped-by-a-migration": {
    area: "Release engineering",
    title: "One new column. A site-wide outage.",
    symptom:
      "Release 2.4 passes every check on an idle database. Roll it out while a report is running and even the old version stops responding. What would you stop first?",
    goal: "Keep p99 below one second with zero errors. The report must finish and 2.4 must see writes made through 2.3.",
    sample: {
      title: "Rollout · 60 seconds",
      events: [
        ["00:00", "Version 2.3 serves 12 requests/s"],
        ["00:05", "The daily report starts"],
        ["00:08", "Version 2.4 starts migrating"],
      ],
      result: "92 failed requests",
      metric: "p99 · 10,001 ms",
    },
  },
};
