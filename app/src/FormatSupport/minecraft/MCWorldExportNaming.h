// CraftMaster Bedrock export filenames.  This is the *Java save folder* naming
// contract, not the in-game level name found in level.dat.
#pragma once

#include <cctype>
#include <stdexcept>
#include <string>

inline std::string MCWorldExportBaseName(const std::string& javaFolderName)
{
    auto trim = [](std::string value) -> std::string
    {
        const size_t first = value.find_first_not_of(" \t\r\n");
        if (first == std::string::npos)
            return {};
        const size_t last = value.find_last_not_of(" \t\r\n");
        return value.substr(first, last - first + 1);
    };

    std::string name = trim(javaFolderName);
    // Use the contents of the final nonempty (...) pair when one exists.
    // Otherwise retain the Java save folder name.  Never concatenate both.
    const size_t close = name.rfind(')');
    if (close != std::string::npos)
    {
        const size_t open = name.rfind('(', close);
        if (open != std::string::npos)
        {
            const std::string inside = trim(name.substr(open + 1, close - open - 1));
            if (!inside.empty())
                name = inside;
        }
    }

    // File names are shared across macOS, Linux and Windows; reject unsafe
    // names rather than silently generate a different world identifier.
    if (name.empty() || name == "." || name == ".." ||
        name.find_first_of("\\/:*?\"<>|") != std::string::npos ||
        name.back() == '.' || name.back() == ' ')
        throw std::invalid_argument("Invalid portable Bedrock export basename for Java folder: " + javaFolderName);
    for (const unsigned char ch : name)
        if (ch < 0x20 || ch == 0x7f)
            throw std::invalid_argument("Control character in Bedrock export basename: " + javaFolderName);

    // Prevent Windows reserved device names, including names with extensions.
    std::string device = name.substr(0, name.find('.'));
    for (char& ch : device)
        ch = static_cast<char>(std::toupper(static_cast<unsigned char>(ch)));
    if (device == "CON" || device == "PRN" || device == "AUX" || device == "NUL" ||
        (device.size() == 4 && (device.rfind("COM", 0) == 0 || device.rfind("LPT", 0) == 0) &&
         device[3] >= '1' && device[3] <= '9'))
        throw std::invalid_argument("Reserved Windows Bedrock export basename: " + name);
    return name;
}
