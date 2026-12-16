# CraftMaster — Xcode Candlewood debugging

This is an **actual `.xcodeproj`** with a shared `Candlewood Debug` scheme. The Xcode build target calls the repository's existing **CMakeLists.txt**: no duplicate C++ project settings, no exporter rewrite, and no change to `./Cinter` lifecycle phases. Its executable is a **Debug (`-g -O0`) native Mac binary**, built separately under sibling `Builds/Applications/CinterForgeCraftMaster/Intermediates/XcodeDebug/`.

1. Unzip **at the root** of your current `cinterforge-craftmaster` checkout; merge these two new items: `CinterForgeCraftMaster.xcodeproj/` and `xcode/`. Don't replace the existing C++ source.
2. Run `./xcode/prepare.command` once. This adjusts the Xcode shared scheme to the actual checkout path and opens Xcode. It does not build or download anything.
3. Choose the **Candlewood Debug** scheme; press **Cmd-R**. The build uses installed CMake, the sibling `cinterforge-leveldb`, and Mac LibArchive. No Setup/Stage phases are run implicitly.
4. Xcode launches the **native CLI directly under LLDB** with arguments: `convert --world "~/Library/Application Support/minecraft/saves/Candlewood (Candlewood)" --dimensions all --data-dir ~/Library/Application Support/minecraft/saves/CinterForge/ReferenceData/Runtime/mac/data`. These are expanded to absolute paths in the scheme by `prepare.command`.
5. On **EXC_BAD_ACCESS / SIGSEGV**, inspect Xcode's Debug Navigator / call stack. Select the first CraftMaster frame, capture `bt all` in the LLDB console and inspect locals. The output source remains untouched.

CMake configure/compile output appears live in Xcode and is mirrored to `../Builds/Logs/CinterForgeCraftMaster/Xcode/`. The Xcode *Run* console displays conversion output; the repo lifecycle `./Cinter test mac` continues to be the normal source of persistent conversion logs.

**Known limits:** The project cannot be compiled here because this environment lacks Xcode/macOS. `prepare.command` updates only scheme absolute paths. Requires full Xcode installed and Mac Setup and Build already completed (the verified runtime mapping closure must exist). Running in Debug may take longer than the Release version that crashed after 45 seconds. This debug project is additive and separate from release outputs; it does not modify `CMakeLists.txt` or fix the crash by itself.
