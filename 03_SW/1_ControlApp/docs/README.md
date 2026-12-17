# ControlApp – Documentation

This folder documents the **ControlApp**. It is the Python/Qt desktop application that
controls the WritingRobot, a planar 5-bar drawing robot. The app is meant to run on a
Raspberry Pi and talk to the STM32 motor board over CAN.

These `.md` files are also **how we agree on changes**. See [How we work](#how-we-work).

## Contents

| File | What you find there |
|------|---------------------|
| [01_overview.md](01_overview.md) | What the app does, the system around it, how to install, run and test it |
| [02_structure.md](02_structure.md) | Folder and module map, dependencies between modules, runtime data flow |
| [03_kinematics.md](03_kinematics.md) | Robot geometry, angle conventions, inverse and forward kinematics as coded |
| [04_communication.md](04_communication.md) | CAN layer: what exists, the message matrix (`MotorCAN.csv`), the gaps |
| [05_testing.md](05_testing.md) | Test suite layout, what is and isn't covered |
| [06_current_state.md](06_current_state.md) | Honest status assessment: what works, verified bugs, technical debt |
| [07_proposals.md](07_proposals.md) | **Open proposals and questions**, waiting for your decision |
| [08_gui_architecture.md](08_gui_architecture.md) | How the GUI is built (MVVM, signals, custom painting) and recipes for changing it |
| [09_done_proposals.md](09_done_proposals.md) | Archive of implemented proposals and answered questions |
| [CHANGELOG.md](CHANGELOG.md) | What got implemented, linked to proposal IDs |

## How we work

The `.md` files are the shared language between you and Claude:

1. **Describe the state.** Files `01`–`06` describe the code as it *is*. If you
   find something wrong in them, fix the text or leave a note. The docs then win,
   and I change the code to match (or tell you why I can't).
2. **Propose.** Every change has an entry in [07_proposals.md](07_proposals.md) with an ID
   (`P-01`, `P-02`, …) and a `Status` field.
3. **Decide.** Edit the `Status` of each proposal:
   - `approved`: implement it
   - `rejected`: drop it
   - `on-hold`: not now
   - `proposed`: not decided yet (the default)

   Write any constraints or answers in its **Your notes** line. Answers to the
   *Open questions* go there too.
4. **Implement.** Tell me "implement approved proposals" (or name IDs). I implement them,
   set the status to `done`, update the docs in `01`–`06` so they describe the new state,
   and add an entry to [CHANGELOG.md](CHANGELOG.md).
5. **New ideas.** Add a new `P-xx` entry yourself, even a one-liner. I'll fill in the details
   and the impact before implementing.

Paths in these docs are relative to `03_SW/1_ControlApp/` unless stated otherwise.
