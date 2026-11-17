<%@ WebHandler Language="C#" Debug="false" Class="Handler" %>

using System;
using System.Web;
using System.IO;
using System.Text;

public class Handler : IHttpHandler
{

    public void ProcessRequest(HttpContext context)
    {
        HttpRequest request = context.Request;
        HttpResponse response = context.Response;
        String remotePath = request.Params.Get("file");
        if (String.IsNullOrEmpty(remotePath))
        {
            GenerateError(response, "You must specify a file path");
            return;
        }
        String decodedPath = Uri.UnescapeDataString(remotePath).Replace('+', ' ');
        String mapPath = request.Params.Get("mapFile");
        String localPath = String.Empty;
        if (!String.IsNullOrEmpty(mapPath))
        {
            String decodedMapPath = Uri.UnescapeDataString(mapPath).Replace('+', ' ');
            String localMapPath = request.MapPath(decodedMapPath);
            int fileStartIndex = decodedPath.IndexOf("/");
            String theMap = decodedPath.Substring(0, fileStartIndex);
            String theFile = decodedPath.Substring(fileStartIndex);
            FileStream f = null;
            try
            {
                try
                {
                    if (!File.Exists(localMapPath))
                    {
                        GenerateError(response, "Could not find map file at " + localMapPath);
                        return;
                    }
                    f = File.OpenRead(localMapPath);
                }
                catch (Exception)
                {
                    GenerateError(response, "Could not create FileStream for map file at " + localMapPath);
                    return;
                }
                long fileSize = 0;
                try
                {
                    fileSize = f.Length;
                }
                catch (Exception)
                {
                    GenerateError(response, "Could not get file size for map file at " + localMapPath);
                    return;
                }
                byte[] buf = new byte[fileSize];
                try
                {
                    f.Read(buf, 0, (int)fileSize);
                }
                catch (Exception)
                {
                    GenerateError(response, "Could not read map file at " + localMapPath);
                    return;
                }
                f.Close();
                String tempString = String.Empty;
                try
                {
                    tempString = Encoding.UTF8.GetString(buf);
                }
                catch (Exception)
                {
                    GenerateError(response, "Could not convert map file to string at " + localMapPath);
                    return;
                }
                bool mapFound = false;
                int currentIndex = 0;
                String mapNodeString = "<DirectoryMapping ";
                currentIndex = tempString.IndexOf(mapNodeString, currentIndex);
                while (currentIndex != -1)
                {
                    int mapNameStartIndex = tempString.IndexOf("name", currentIndex);
                    int mapPathStartIndex = tempString.IndexOf("\"", mapNameStartIndex) + 1;
                    int mapPathEndIndex = tempString.IndexOf("\"", mapPathStartIndex);

                    String parsedMapName = tempString.Substring(mapPathStartIndex, mapPathEndIndex);


                    if (parsedMapName.CompareTo(theMap) == 0)
                    {
                        //We found the mapping - get the root
                        int rootStartIndex = tempString.IndexOf("root", currentIndex);
                        int rootPathStartIndex = tempString.IndexOf("\"", rootStartIndex) + 1;
                        int rootPathEndIndex = tempString.IndexOf("\"", rootPathStartIndex);
                        mapFound = true;
                        localPath = tempString.Substring(rootPathStartIndex, rootPathEndIndex) + theFile;
                        break;
                    }
                    currentIndex = tempString.IndexOf(mapNodeString, currentIndex);
                }
                if (mapFound == false)
                {
                    GenerateError(response, "Map " + theMap + " NOT found in map file " + localMapPath);
                    return;
                }
            }
            catch (Exception)
            {
                GenerateError(response, "Could not open map file.");
                return;
            }
        }
        else
            localPath = request.MapPath(decodedPath);
        if (String.IsNullOrEmpty(localPath))
        {
            GenerateError(response, "You must specify a file path");
            return;
        }
        long beginByte = 0;
        long endByte = 0;
        long requestType = 0;

        String beginString = request.Params.Get("begin");
        if (!String.IsNullOrEmpty(beginString))
        {
            beginByte = Convert.ToInt64(beginString);
        }

        String endString = request.Params.Get("end");
        if (!String.IsNullOrEmpty(endString))
        {
            endByte = Convert.ToInt64(endString);
        }

        String typeString = request.Params.Get("requestType");
        if (!String.IsNullOrEmpty(typeString))
        {
            requestType = Convert.ToInt64(typeString);
        }

        int headerSize = 0;
        long requestSize = endByte - beginByte;
        if (requestSize < 0)
        {
            GenerateError(response, "The end byte must be greater than the begin byte");
            return;
        }
        if (requestType == 0)
        {
            String headerSizeString = request.Params.Get("head");
            if (!String.IsNullOrEmpty(headerSizeString))
                headerSize = Convert.ToInt32(headerSizeString);
            String errorMessage = "Tile retrieval error";
            byte[] theBytes = handleTileRequest(localPath, beginByte, endByte, headerSize);
            if (theBytes != null)
            {
                response.ContentType = "image/jpeg";
                response.BinaryWrite(theBytes);
                response.Flush();
            }
            else
            {
                GenerateError(response, errorMessage);
            }
        }
        else if (requestType == 1 || requestType == 2)
        {
            String theString = handleHeaderRequest(localPath, beginByte, endByte, requestType);
            response.ContentType = "text/plain";
            response.Write(theString);
            response.Flush();
        }
    }

    public bool IsReusable
    {
        get
        {
            return true;
        }
    }
    public void GenerateError(HttpResponse response, String errorString)
    {
        try
        {
            response.ContentType = "text/plain";
            response.Write("Error=1&reply_data=" + errorString + "&Usage=file,begin,end,requestType,head");
        }
        catch (Exception)
        {
            return;
        }
    }
    public byte[] handleTileRequest(String localPath, long beginByte, long endByte, int inputHeaderSize)
    {
        try
        {
            long requestSize = endByte - beginByte;
            int sizeOfPFFHeader = 1060;
            int count = 0;
            if (File.Exists(localPath))
            {
                byte[] v2 = new byte[4];
                FileStream in2 = File.OpenRead(localPath);
                int bytesSkipped = 0;
                //If request size is 0, this is thumbnail request, get header size
                int tileCount = 0;
                if (requestSize == 0)
                {
                    in2.Seek(8, SeekOrigin.Begin);
                    in2.Read(v2, 0, 4);
                    int version = (int)v2[3] + (int)(v2[2] << 8) + (int)(v2[1] << 16) + (int)(v2[0] << 24);
                    if (version != 106)
                    {
                        in2.Close();
                        return null;
                    }
                    bytesSkipped = 116;
                    in2.Seek(104, SeekOrigin.Current);
                    in2.Read(v2, 0, 4);
                    inputHeaderSize = (int)v2[3] + (int)(v2[2] << 8) + (int)(v2[1] << 16) + (int)(v2[0] << 24);
                    if (inputHeaderSize <= 0)
                        return null;
                    bytesSkipped += 4;
                    in2.Read(v2, 0, 4);
                    int imageCount = (int)v2[3] + (int)(v2[2] << 8) + (int)(v2[1] << 16) + (int)(v2[0] << 24);
                    if (imageCount > 1)
                        return null;
                    bytesSkipped += 4;
                    in2.Read(v2, 0, 4);
                    tileCount = (int)v2[3] + (int)(v2[2] << 8) + (int)(v2[1] << 16) + (int)(v2[0] << 24);
                    if (tileCount < 1)
                        return null;
                    bytesSkipped += 4;
                }
                //Read JPEG header if exists
                int totalJPEGHeaderSize = 4;
                int[] jpegHeaderSize = null;
                byte[][] jpegHeaderData = null;
                int numJPEGHeaders = 0;
                if (inputHeaderSize > 0)
                {
                    //Skip header
                    in2.Seek(sizeOfPFFHeader - bytesSkipped, SeekOrigin.Current);
                    bytesSkipped = sizeOfPFFHeader;

                    in2.Read(v2, 0, 4);
                    numJPEGHeaders = (int)v2[3] + (int)(v2[2] << 8) + (int)(v2[1] << 16) + (int)(v2[0] << 24);
                    jpegHeaderSize = new int[numJPEGHeaders];
                    jpegHeaderData = new byte[numJPEGHeaders][];
                    bytesSkipped += 4;
                    for (int header = 0; header < numJPEGHeaders; header++)
                    {
                        in2.Read(v2, 0, 4);
                        jpegHeaderSize[header] = (int)v2[3] + (int)(v2[2] << 8) + (int)(v2[1] << 16) + (int)(v2[0] << 24);
                        bytesSkipped += 4;
                        totalJPEGHeaderSize += 4;

                        jpegHeaderData[header] = new byte[jpegHeaderSize[header]];
                        count = in2.Read(jpegHeaderData[header], 0, jpegHeaderSize[header]);
                        bytesSkipped += jpegHeaderSize[header];
                        totalJPEGHeaderSize += jpegHeaderSize[header];
                    }
                }
                // read tile data
                byte[] buf = null;
                if (requestSize == 0)
                {
                    int endOfHeaderSize = inputHeaderSize - 8 - totalJPEGHeaderSize;
                    if (endOfHeaderSize < 0)
                        return null;
                    byte[] tempBuf = new byte[endOfHeaderSize];
                    count = in2.Read(tempBuf, 0, endOfHeaderSize);
                    in2.Read(v2, 0, 4);
                    int thumbSize = (int)v2[3] + (int)(v2[2] << 8) + (int)(v2[1] << 16) + (int)(v2[0] << 24);
                    if (thumbSize < 0)
                        return null;
                    buf = new byte[thumbSize];
                    System.Array.Copy(tempBuf, endOfHeaderSize - thumbSize - 16, buf, 0, thumbSize);
                    requestSize = thumbSize;
                }
                else
                {
                    if (numJPEGHeaders > 0)
                        requestSize -= 4;

                    //Read tile out of byte range provided
                    in2.Seek(beginByte - bytesSkipped, SeekOrigin.Current);
                    buf = new byte[(int)(requestSize)];
                    count = in2.Read(buf, 0, (int)requestSize);
                }
                int headerIndex = 0;
                if (numJPEGHeaders > 0)
                {
                    in2.Read(v2, 0, 4);
                    headerIndex = (int)v2[3] + (int)(v2[2] << 8) + (int)(v2[1] << 16) + (int)(v2[0] << 24);
                }
                in2.Close();
                byte[] outBytes = null;
                int bytesWritten = 0;
                if (numJPEGHeaders > 0)
                {
                    outBytes = new byte[jpegHeaderData[headerIndex].Length + buf.Length];
                    System.Array.Copy(jpegHeaderData[headerIndex], 0, outBytes,
                                   0, jpegHeaderData[headerIndex].Length);
                    bytesWritten = jpegHeaderData[headerIndex].Length;
                }
                else
                {
                    outBytes = new byte[buf.Length];
                }
                System.Array.Copy(buf, 0, outBytes, bytesWritten, buf.Length);
                return outBytes;
            }
        }
        catch (Exception)
        {
            return null;
        }
        return null;
    }
    public String handleHeaderRequest(String localPath, long beginByte, long endByte, long requestType)
    {
        try
        {
            if (!File.Exists(localPath))
                return "";
            long requestSize = endByte - beginByte;
            byte[] v2 = new byte[4];
            if (requestType == 1)
            {
                //Read in the bytes
                FileStream in2 = File.OpenRead(localPath);
                byte[] buf = new byte[(int)(1040 - 128 + 12 - 16)];
                int count = 0;
                in2.Seek(8, SeekOrigin.Begin);
                in2.Read(v2, 0, 4);
                int version = (int)v2[3] + (int)(v2[2] << 8) + (int)(v2[1] << 16) + (int)(v2[0] << 24);
                count = in2.Read(buf, (int)beginByte, (int)(96));
                in2.Read(v2, 0, 4);
                int tileSize = (int)v2[3] + (int)(v2[2] << 8) + (int)(v2[1] << 16) + (int)(v2[0] << 24);
                in2.Read(v2, 0, 4);
                int interactionMode = (int)v2[3] + (int)(v2[2] << 8) + (int)(v2[1] << 16) + (int)(v2[0] << 24);
                if (version < 106)
                    tileSize = 64;
                in2.Read(v2, 0, 4);
                int headerSize = (int)v2[3] + (int)(v2[2] << 8) + (int)(v2[1] << 16) + (int)(v2[0] << 24);
                in2.Read(v2, 0, 4);
                int imageCount = (int)v2[3] + (int)(v2[2] << 8) + (int)(v2[1] << 16) + (int)(v2[0] << 24);
                in2.Read(v2, 0, 4);
                int tileCount = (int)v2[3] + (int)(v2[2] << 8) + (int)(v2[1] << 16) + (int)(v2[0] << 24);
                in2.Seek(12, SeekOrigin.Current);
                in2.Read(v2, 0, 4);
                int isZA = (int)v2[3] + (int)(v2[2] << 8) + (int)(v2[1] << 16) + (int)(v2[0] << 24);
                count = in2.Read(buf, 0, buf.Length);
                in2.Read(v2, 0, 4);
                int imageWidth = (int)v2[3] + (int)(v2[2] << 8) + (int)(v2[1] << 16) + (int)(v2[0] << 24);
                in2.Read(v2, 0, 4);
                int imageHeight = (int)v2[3] + (int)(v2[2] << 8) + (int)(v2[1] << 16) + (int)(v2[0] << 24);
                String outString = "<PFFHEADER WIDTH=\"" + Convert.ToString(imageWidth);
                outString += "\" HEIGHT=\"" + Convert.ToString(imageHeight);
                outString += "\" NUMTILES=\"" + Convert.ToString(tileCount);
                outString += "\" NUMIMAGES=\"" + Convert.ToString(imageCount);
                outString += "\" HEADERSIZE=\"" + Convert.ToString(headerSize);
                outString += "\" VERSION=\"" + Convert.ToString(version);
                outString += "\" ZA=\"" + Convert.ToString(isZA);
                outString += "\" TILESIZE=\"" + Convert.ToString(tileSize);
                outString += "\" />";
                String totalOutString = "Error=0&newSize=" +
                    Convert.ToString(outString.Length) + "&reply_data=" + outString;

                int newLength = totalOutString.Length + 1;
                totalOutString += "\r\n";
                in2.Close();

                return totalOutString;
            }
            else if (requestType == 2)
            {
                byte[] v = new byte[8];
                //Read in the bytes
                FileStream in2 = File.OpenRead(localPath);

                in2.Seek((int)beginByte, SeekOrigin.Begin);

                in2.Read(v, 0, 8);
                long startOffset = (long)v[7] + (((long)v[6]) << 8) + (((long)v[5]) << 16) + (((long)v[4]) << 24) +
                    (((long)v[3]) << 32) + (((long)v[2]) << 40) + (((long)v[1]) << 48) + (((long)v[0]) << 56);

                long endOffset = startOffset;

                long numIndexes = (endByte - beginByte) / 8;

                String outString = Convert.ToString(startOffset) + ",";
                int newLength = outString.Length + 9 * (int)numIndexes;

                String totalOutString = "Error=0&newSize=" +
                    Convert.ToString(newLength) + "&begin=" +
                    Convert.ToString((int)beginByte) + "&end=" +
                    Convert.ToString((int)endByte) + "&reply_data=" + outString;

                newLength = totalOutString.Length + 9 * (int)numIndexes + 1;

                long offsetDiff = 0;

                //Substitute approach for possible NumberFormat class limitation:
                String[] spaces = new String[8];
                spaces[0] = " ";
                spaces[1] = "  ";
                spaces[2] = "   ";
                spaces[3] = "    ";
                spaces[4] = "     ";
                spaces[5] = "      ";
                spaces[6] = "       ";
                spaces[7] = "        ";

                for (int i = 0; i < numIndexes; i++)
                {
                    offsetDiff += endOffset - startOffset;
                    String output;

                    output = Convert.ToString((int)offsetDiff);
                    int length = output.Length;

                    if (length < 9 && length > 0)
                    {
                        totalOutString += spaces[8 - length];
                    }
                    totalOutString += output;

                    startOffset = endOffset;
                    in2.Read(v, 0, 8);
                    endOffset = (long)v[7] + (((long)v[6]) << 8) + (((long)v[5]) << 16) + (((long)v[4]) << 24) +
                    (((long)v[3]) << 32) + (((long)v[2]) << 40) + (((long)v[1]) << 48) + (((long)v[0]) << 56);
                }
                in2.Close();

                totalOutString += "\r\n";

                return totalOutString;
            }
        }
        catch (Exception)
        {
            return "";
        }
        return "";
    }}