<p align="center"><img src="banner.svg" width="640" alt="Hermes Roster: HR for your AI agents. We hire the best model for every role, at a fair salary."></p>

# Documentation

Two sets. The user set tells you how to get a plan into Hermes; the project set tells you what the app must stay true to when you change it.

| Set | Read it when | What is inside |
|---|---|---|
| **[User](user/README.md)** | you installed the Hermes Roster plugin and want the right model in every alias and slot | onboarding by command line and by page, every command and option, how the choice is computed |
| **[Project](project/README.md)** | you change the code, the page or the interface | product requirements, design system, architecture |

## Layout

```
docs/
├── README.md            this page: what is here, and which doc to open
├── user/
│   ├── README.md        the user set: reading order and table of contents
│   ├── cli.md           command line: onboarding, commands, options, weights file
│   ├── ui.md            the page in Hermes: onboarding, screens, saving to Hermes
│   ├── method.md        how a model is chosen: axes, score, prices, aliases, data
│   └── img/             screenshots, rendered from the running page
└── project/
    ├── README.md        the project set: reading order and table of contents
    ├── prd.md           what the product is for, what it does, what it refuses to do
    ├── design.md        the interface: tokens, type, components, states
    └── architecture.md  modules, data pipeline, write path, page API, new provider
```

Source, issues and releases: [github.com/damru/hermes-roster](https://github.com/damru/hermes-roster).
