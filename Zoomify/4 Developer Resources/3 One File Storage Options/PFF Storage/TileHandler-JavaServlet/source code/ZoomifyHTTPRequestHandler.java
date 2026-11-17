package zoomifyservlet;

/*
 * To change this license header, choose License Headers in Project Properties.
 * To change this template file, choose Tools | Templates
 * and open the template in the editor.
 */

/**
 *
 * @author alan
 */
import java.io.*;
import java.awt.*;
import java.awt.image.*;
import java.net.*;
import java.lang.Object.*;

public class ZoomifyHTTPRequestHandler {
    
  private boolean m_isServlet = false;
  private String m_errorMessage="Unknown Error";

  public ZoomifyHTTPRequestHandler()
  {

  }

  public void setIsServlet(boolean isServlet)
  {
    m_isServlet = isServlet;
  }

  public String getErrorMessage()
  {
    return m_errorMessage;
  }

  public byte[] handleTileRequest(String localPath, long beginByte,
                                  long endByte, int inputHeaderSize)
  {
    try
    {
        long requestSize = endByte - beginByte;
	int sizeOfPFFHeader=1060;


        int count = 0;

        //Read bytes
        File file = new File(localPath);

        boolean readAllowed = false;
        FileInputStream in = null;
        DataInputStream in2 = null;
        while (!readAllowed)
        {
            try
            {
                in = new FileInputStream(file);
                in2 = new DataInputStream(in);
                readAllowed = true;
            }
            catch (Exception e)
            {
                e.printStackTrace();
                readAllowed = false;
                m_errorMessage="Could not open file";
                return null;
            }
        }

        long bytesSkipped = 0;
        //If request size is 0, this is thumbnail request, get header size
        int tileCount=0;
        if(requestSize==0)
	{
            //If request size is 0, this is thumbnail request, get thumbnail
            //Make sure version is new enough
            in2.skipBytes(8);
            int version = in2.readInt();
            if(version != 106)
            {
                m_errorMessage="Version is not compatible with thumbnail generation.";
                return null;
            }

	  	//Skip top the header
            bytesSkipped = 116;
            in2.skipBytes(104);

            //Read header size
            inputHeaderSize = in2.readInt();
            if(inputHeaderSize <= 0)
            {
                m_errorMessage="No JPEG headers, can't get thumbnail";
                return null;
            }
            bytesSkipped+=4;

            //Read image count
            int imageCount = in2.readInt();
            if(imageCount > 1)
            {
                m_errorMessage="Image count = " + imageCount;
                return null;
            }
            bytesSkipped+=4;

            //Read tile count
            tileCount = in2.readInt();
            if(tileCount < 1)
            {
                m_errorMessage="Tile count < 1";
                return null;
            }
            bytesSkipped+=4;

            //m_errorMessage="tileCount=" + tileCount + " imageCount=" + imageCount + " inputHeaderSize=" + inputHeaderSize;
            // return null;

        }

        //Read JPEG header if exists
        int totalJPEGHeaderSize=4;
        int[] jpegHeaderSize = null;
	byte[][] jpegHeaderData = null; 
        int numJPEGHeaders = 0;
        if (inputHeaderSize > 0)
        {

      	//Skip header
            in2.skipBytes((int)(sizeOfPFFHeader-bytesSkipped));
            bytesSkipped = sizeOfPFFHeader;

            numJPEGHeaders = in2.readInt();
            jpegHeaderSize = new int[numJPEGHeaders];
            jpegHeaderData = new byte[numJPEGHeaders][]; 
            bytesSkipped += 4;

            for (int header = 0; header < numJPEGHeaders; header++)
            {
                jpegHeaderSize[header] = in2.readInt();
                bytesSkipped += 4;
		totalJPEGHeaderSize += 4;

                jpegHeaderData[header] = new byte[jpegHeaderSize[header]];

                count = in2.read(jpegHeaderData[header], (int) 0,
                       (int) (jpegHeaderSize[header]));
                bytesSkipped += jpegHeaderSize[header];
		totalJPEGHeaderSize += jpegHeaderSize[header];
            }
        }

        //Read tile data
        byte[] buf=null;

        if(requestSize==0)
	{
	  	 //Thumbnail located here. Size is inputHeaderSize-totalJPEGHeaderSize. Subtract 8 for header index and data size.
            int endOfHeaderSize=inputHeaderSize-8-totalJPEGHeaderSize;
            if(endOfHeaderSize < 0)
            {
	  	 	m_errorMessage="endOfHeaderSize size < 0 inputHeaderSize=" + inputHeaderSize + " bytesSkipped=" + bytesSkipped + " thumbSize=" + endOfHeaderSize;
                return null;
            }
            byte []tempBuf=new byte[endOfHeaderSize];
            count = in2.read(tempBuf);

            int thumbSize=in2.readInt();
            if(thumbSize < 0)
            {
	   	m_errorMessage="Thumb size < 0 endOfHeaderSize=" + endOfHeaderSize + " thumbSize=" + thumbSize + " totalJPEGHeaderSize=" + totalJPEGHeaderSize + " inputHeaderSize=" + inputHeaderSize;
         	return null;
            }
            buf = new byte[ (int) (thumbSize)];
            System.arraycopy(tempBuf, endOfHeaderSize-thumbSize-16, buf, 0, thumbSize);
            requestSize=thumbSize;
        }
	else
	{
	  	//If there is a JPEG header, don't read in it's index
            if(numJPEGHeaders > 0)
                requestSize -=4;

            //Read tile out of byte range provided
            //in2.skipBytes( (int) beginByte - bytesSkipped);
            in2.skip(beginByte - bytesSkipped);
            buf = new byte[ (int) (requestSize)];
            count = in2.read(buf);
        }

        int headerIndex = 0;
        if(numJPEGHeaders > 0)
            headerIndex=in2.readInt();
        in2.close();

        byte[] outBytes=null;
        int bytesWritten=0;
        //JPEG tile - write
        if(m_isServlet)
        {
            if(numJPEGHeaders > 0)
            {
		outBytes = new byte[jpegHeaderData[headerIndex].length + buf.length];
		System.arraycopy(jpegHeaderData[headerIndex], 0, outBytes,
                       0, jpegHeaderData[headerIndex].length);
                bytesWritten = jpegHeaderData[headerIndex].length;
            }
            else
            {
		outBytes = new byte[buf.length];
            }
        }
        else
        {
            long contentLength = 0;

            if (numJPEGHeaders > 0)
            {
                byte[] contentHeaderBytes;
                contentLength = requestSize + jpegHeaderData[headerIndex].length;
                String contentLengthString = "Content-length: " + contentLength +
                    "\r\n\r\n";

              //Copy to byte array
                int numHeaderBytes = contentLengthString.length();
                contentHeaderBytes = new byte[numHeaderBytes];
                contentHeaderBytes = contentLengthString.getBytes();

                outBytes = new byte[numHeaderBytes +
                jpegHeaderData[headerIndex].length + buf.length];

                System.arraycopy(contentHeaderBytes, 0, outBytes, 0,
                          contentHeaderBytes.length);
                System.arraycopy(jpegHeaderData[headerIndex], 0, outBytes,
                          numHeaderBytes, jpegHeaderData[headerIndex].length);
                bytesWritten = numHeaderBytes + jpegHeaderData[headerIndex].length;

            }
            else
            {
                contentLength = requestSize;
                String contentLengthString = "Content-length: " + contentLength +
                    "\r\n\r\n";

                //Copy to byte array
                int numHeaderBytes = contentLengthString.length();
                byte [] contentHeaderBytes = contentLengthString.getBytes();

                outBytes = new byte[numHeaderBytes + buf.length];

                System.arraycopy(contentHeaderBytes, 0, outBytes, 0,
                   contentHeaderBytes.length);

                bytesWritten = numHeaderBytes;

            }
        }
        System.arraycopy(buf, 0, outBytes, bytesWritten, buf.length);

        return outBytes;
    }
    catch (Exception e)
    {
        e.printStackTrace();
        m_errorMessage="Unknown tile retrieval error";
        return null;
    }
  }

  public String handleHeaderRequest(String originalString,String localPath, long beginByte,
                                    long endByte, long requestType)
  {
    try
    {
        long requestSize = endByte - beginByte;

        if (requestType == 1)
        {
            //Read in the bytes
            File file = new File(localPath);
            FileInputStream in = new FileInputStream(file);
            DataInputStream in2 = new DataInputStream(in);

            byte[] buf = new byte[ (int) (1040 - 128 + 12 - 16)];

            int count = 0;

            in2.skipBytes(8);
            int version = in2.readInt();
            count = in2.read(buf, (int) beginByte, (int) (96));
            int tileSize = in2.readInt();
            int interactionMode = in2.readInt();
            if (version < 106)
                tileSize = 64;
            int headerSize = in2.readInt();
            int imageCount = in2.readInt();
            int tileCount = in2.readInt();

            in2.skipBytes(12);
            int isZA = in2.readInt();

            count = in2.read(buf);

            int imageWidth = in2.readInt();
            int imageHeight = in2.readInt();

            in2.close();

            //Header

            String outString = "<PFFHEADER WIDTH=\"" + Integer.toString(imageWidth);
            outString += "\" HEIGHT=\"" + Integer.toString(imageHeight);
            outString += "\" NUMTILES=\"" + Integer.toString(tileCount);
            outString += "\" NUMIMAGES=\"" + Integer.toString(imageCount);
            outString += "\" HEADERSIZE=\"" + Integer.toString(headerSize);
            outString += "\" VERSION=\"" + Integer.toString(version);
            outString += "\" ZA=\"" + Integer.toString(isZA);
            outString += "\" TILESIZE=\"" + Integer.toString(tileSize);
            outString += "\" />";

            String totalOutString = "Error=0&newSize=" +
            Integer.toString(outString.length()) + "&reply_data=" + outString;

            int newLength = totalOutString.length() + 1;

            if (m_isServlet == false)
            {
                String tempString = totalOutString;
                totalOutString = "Content-length: " + newLength + "\r\n\r\n";
                totalOutString += tempString;
            }

            totalOutString += "\r\n";

            return totalOutString;
        }
        else if(requestType==2)
        {
            //Read in the bytes
            File file = new File(localPath);
            FileInputStream in = new FileInputStream(file);
            DataInputStream in2 = new DataInputStream(in);

            //in2.skipBytes( (int) beginByte);
            in2.skip(beginByte);
            long startOffset = in2.readLong();
            long endOffset = startOffset;

            long numIndexes = (endByte - beginByte) / 8;

            String outString = Long.toString(startOffset) + ",";
            int newLength = outString.length() + 9 * (int) numIndexes;

            String totalOutString = "Error=0&newSize=" +
            Integer.toString(newLength) + "&begin=" +
            Long.toString(beginByte) + "&end=" +
            Long.toString(endByte) + "&reply_data=" + outString;
            newLength = totalOutString.length() + 9 * (int) numIndexes + 1;

            if (m_isServlet == false)
            {
                String tempString = totalOutString;
                totalOutString = "Content-length: " + newLength + "\r\n\r\n";
                totalOutString += tempString;
            }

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

                output = Integer.toString( (int) offsetDiff);
                int length = output.length();

                if (length < 9 && length > 0)
                {
                    totalOutString += spaces[8 - length];
                }
                totalOutString += output;

                startOffset = endOffset;
                endOffset = in2.readLong();
            }
            in2.close();

            totalOutString += "\r\n";

            return totalOutString;
        }
	else if(requestType==3 || requestType==4)
        {

            File dir=null;
            String outString="";

            if(requestType==3)
            {
                dir= new File(localPath);
		String[] entries;

		if (!dir.isDirectory())
		{
                    return "";
		}

		entries = dir.list();



		outString += "<ZoomifyDirectory>\r\n";

		for(int i = 0; i < entries.length; i++)
		{
                    File fileEntry = new File(entries[i]);
                    boolean isDirectory=false;
                    if (fileEntry.isDirectory())
			isDirectory=true;
                    outString += "\t<entry name='" + entries[i] + "' isDirectory='" + isDirectory + "' />\r\n";
                    //list.addItem();
		}

		outString += "</ZoomifyDirectory>\r\n\0";
            }
            else
            {
		//Get desktop listing
		System.out.println();
		String []deviceList=new String[512];
		int numDevices;
        	numDevices=GetAbsoluteList(originalString,deviceList);

            	outString += "<ZoomifyDesktopDirectory>\r\n";

		for(int i = 0; i < numDevices; i++)
		{
                    boolean isDirectory=false;
                    if (deviceList[i].charAt(deviceList[i].length()-1)== System.getProperty("file.separator").charAt(0))
			isDirectory=true;
                    outString += "\t<entry name='" + deviceList[i] + "' isDirectory='" + isDirectory + "' />\r\n";

                    //list.addItem();
		}
		outString += "</ZoomifyDesktopDirectory>\r\n\0";
            }



            int stringLength = outString.length();

            if (m_isServlet == false)
            {
                String tempString = outString;
                outString = "Content-length: " + stringLength + "\r\n\r\n";
                outString += tempString;
            }

            //outString += "\r\n";

            return outString;
        }
	else
	{
            return "Error - request type";
	}
    }

    catch (Exception e)
    {
      e.printStackTrace();
      return "Error - exception " + e.getMessage();
    }
  }

    private int GetAbsoluteList(String rootPath,String []list)
    {
        String osDetection=System.getProperty("mrj.version");

	if(rootPath.compareTo("/")==0 && osDetection==null)
	{
            char slash = '\\';
            char c;
            System.out.println("\nStarting Java 1 FindDiskDevices\n");

            int numDevices=0;
            for (c = 'c'; c <= 'z'; c++)
            {
                String driveName = new String(c + ":" );
		System.out.println( "Testing: " + driveName );

		File rootDir = new File( driveName + slash );

		if ( (rootDir != null) && (rootDir.exists() ) )
		{
                    list[numDevices]=rootDir.getAbsolutePath();
                    numDevices++;
                    System.out.println("\tDevice: " + driveName + " exists");
		}
            } // end for (c = 'c'...)
            return numDevices;
        }
	else
	{
            File dir= new File(rootPath);
            String[] entries;

            if (!dir.isDirectory())
            {
                return 0;
            }

            entries = dir.list();
            int numDirs=0;
            for(int i = 0; i < entries.length; i++)
            {
                File fileEntry = new File(rootPath + entries[i]);
		if (fileEntry.isDirectory())
                    list[numDirs]=entries[i] + System.getProperty("file.separator");
		else
                    list[numDirs]=entries[i];
		numDirs++;
            }
            return numDirs;
        }
    }
}
