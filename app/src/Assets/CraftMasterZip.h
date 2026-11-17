//
//  CraftMaster
//
//  Copyright (c) 2015 falco. All rights reserved.
//


#ifndef __MCZip__
#define __MCZip__

#include <sys/stat.h>
#include <vector>
#include <string>
// ZIP implementation supplied by the standalone native CLI host adapter.

#  ifdef __cplusplus
extern "C" {
#  endif /* __cplusplus */

int MCUnzip(std::string zipPath, std::string unzipPath, std::string skipExtension);
int MCZip(std::string zipPath, std::vector<std::string> &zipFilePaths, std::string &rootPath);
int MCZipDirectory(std::string zipPath, std::string srcPath);

#  ifdef __cplusplus
}
#  endif /* __cplusplus */

#endif

