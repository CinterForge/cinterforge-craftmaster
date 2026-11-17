package zoomifyservlet;

/*
 * To change this license header, choose License Headers in Project Properties.
 * To change this template file, choose Tools | Templates
 * and open the template in the editor.
 */
import javax.servlet.ServletException;
import javax.servlet.http.HttpServlet;
import javax.servlet.http.HttpServletRequest;
import javax.servlet.http.HttpServletResponse;
import java.io.*;
import java.util.*;
import java.text.*;
import java.net.*;
import javax.servlet.ServletInputStream;

/**
 *
 * @author alan
 */
public class ZoomifyServlet extends HttpServlet {

    /**
     * Processes requests for both HTTP <code>GET</code> and <code>POST</code>
     * methods.
     *
     * @param request servlet request
     * @param response servlet response
     * @throws ServletException if a servlet-specific error occurs
     * @throws IOException if an I/O error occurs
     */

    // <editor-fold defaultstate="collapsed" desc="HttpServlet methods. Click on the + sign on the left to edit the code.">
    /**
     * Handles the HTTP <code>GET</code> method.
     *
     * @param request servlet request
     * @param response servlet response
     * @throws ServletException if a servlet-specific error occurs
     * @throws IOException if an I/O error occurs
     */
    @Override
    protected void doGet(HttpServletRequest request, HttpServletResponse response)
            throws ServletException, IOException
    {
        
        try
	{
            String remotePath=request.getParameter("file");
            if(remotePath == null)
            {
		GenerateError(response,"You must specify a file path");
		return;
            }
            String decodedPath=URLDecoder.decode(remotePath);
            String localPath=null;
            String mapPath=request.getParameter("mapFile");
            if(mapPath != null)
            {

                //Open, read, and parse the map file looking for our file mapping
		String decodedMapPath=URLDecoder.decode(mapPath);
		String localMapPath=request.getRealPath(decodedMapPath);
		int fileStartIndex=decodedPath.indexOf("/");
		String theMap=decodedPath.substring(0,fileStartIndex);
		String theFile=decodedPath.substring(fileStartIndex);

		try
        	{
                    File file;
                    try
                    {
			file = new File(localMapPath);
                    }
                    catch(Exception e)
                    {
     			GenerateError(response,"Could not open map file at " + localMapPath);
     			return;
                    }
                    FileInputStream in = null;
                    try
                    {
			in = new FileInputStream(file);
                    }
                    catch(Exception e)
                    {
     			GenerateError(response,"Could not create FileInputStream for map file at " + localMapPath);
     			return;
                    }
                    int fileSize=0;
                    try
                    {
			fileSize=in.available();
                    }
                    catch(Exception e)
                    {
     			GenerateError(response,"Could not get file size for map file at " + localMapPath);
     			return;
                    }

                    DataInputStream in2 = new DataInputStream(in);
                    byte[] buf = new byte[ fileSize ];
                    try
                    {
			in2.readFully(buf);
                    }
                    catch(Exception e)
                    {
			GenerateError(response,"Could not read map file at " + localMapPath);
            		return;
                    }   


                    in2.close();

                    String tempString=new String(buf);

                    boolean mapFound=false;
                    int currentIndex=0;
                    String mapNodeString="<DirectoryMapping ";
                    currentIndex=tempString.indexOf(mapNodeString,currentIndex);
                    while(currentIndex != -1)
                    {
			int mapNameStartIndex=tempString.indexOf("name",currentIndex);
			int mapPathStartIndex=tempString.indexOf("\"",mapNameStartIndex)+1;
			int mapPathEndIndex=tempString.indexOf("\"",mapPathStartIndex);

			String parsedMapName=tempString.substring(mapPathStartIndex,mapPathEndIndex);

			if(parsedMapName.compareTo(theMap) == 0)
			{
                            //We found the mapping - get the root
                            int rootStartIndex=tempString.indexOf("root",currentIndex);
                            int rootPathStartIndex=tempString.indexOf("\"",rootStartIndex)+1;
                            int rootPathEndIndex=tempString.indexOf("\"",rootPathStartIndex);
                            mapFound=true;
                            localPath=tempString.substring(rootPathStartIndex,rootPathEndIndex) + theFile;
                            break;
			}
			currentIndex=tempString.indexOf(mapNodeString,currentIndex);

                    }


                    if(mapFound == false)
                    {
			GenerateError(response,"Map " + theMap + " NOT found in map file " + localMapPath);
     			return;
                    }

     		}
     		catch(Exception e)
     		{
                    GenerateError(response,"Could not open map file.");
                    return;
     		}
            }
            else
            {
		localPath=request.getRealPath(decodedPath);
		if(localPath == null)
		{
                    GenerateError(response,"You must specify a valid file path");
                    return;
		}
            }


            long beginByte=0;
	    long endByte=0;
	    long requestType=0;

            String beginString=request.getParameter("begin");
            if(beginString != null)
            {
		beginByte=Long.valueOf(beginString).longValue();
            }

            String endString=request.getParameter("end");
            if(endString != null)
            {
		endByte=Long.valueOf(request.getParameter("end")).longValue();
            }

            String typeString=request.getParameter("requestType");
            if(typeString != null)
            {
            	requestType=Integer.valueOf(request.getParameter("requestType")).intValue();
            }
            int headerSize=0;
	    long requestSize=endByte-beginByte;
	    if(requestSize < 0)
	    {
	       	GenerateError(response,"The end byte must be greater than the begin byte");
	     	return;
            }

            ZoomifyHTTPRequestHandler requestHandler;
            requestHandler = new ZoomifyHTTPRequestHandler();
            requestHandler.setIsServlet(true);

            if(requestType == 0)
	    {
	    	String headerSizeString=request.getParameter("head");
	      	if(headerSizeString!=null)
	       	{
                    headerSize=Integer.valueOf(headerSizeString).intValue();
	        }
	        else
                    headerSize=0;

	        String errorMessage="Tile retrieval error";
	        byte []theBytes=requestHandler.handleTileRequest(localPath,beginByte,endByte,headerSize);
	        if(theBytes == null)
	        {
                    GenerateError(response,requestHandler.getErrorMessage());
                    return;
	        }
	        else
	        {
                    OutputStream out = response.getOutputStream();
		    response.setContentType("image/jpeg");
		    response.setContentLength(theBytes.length);
		    out.write(theBytes);
		    out.flush();
		    out.close();
		}
            }
	    else if(requestType==1 || requestType==2)
	    {
                PrintWriter out = response.getWriter();
	        response.setContentType("text/plain");
	        String theString=requestHandler.handleHeaderRequest(decodedPath,localPath,beginByte,endByte,requestType);
	        response.setContentLength(theString.length());
	        out.print(theString);
	        out.flush();
	        out.close();
	    }
        }
	catch (Exception e)
	{
            e.printStackTrace();
            return;
	}
    }

    /**
     * Handles the HTTP <code>POST</code> method.
     *
     * @param request servlet request
     * @param response servlet response
     * @throws ServletException if a servlet-specific error occurs
     * @throws IOException if an I/O error occurs
     */
    @Override
    protected void doPost(HttpServletRequest request, HttpServletResponse response)
            throws ServletException, IOException
    {
            File file;
            FileOutputStream out2;
            DataOutputStream out3;
            String errorMessage="";

            response.setContentType("text/html");
            java.io.PrintWriter out = new  java.io.PrintWriter(response.getOutputStream());


            String queryString=request.getQueryString();
            if(queryString.length() < 6)
            {
		out.println("Zoomify POST Servlet - specify file= on URL and POST file contents.  This servlet is meant to work with Flash load commands.");
            }

            String filePath=queryString.substring(5,queryString.length());


            ServletInputStream in=null;
            int bytesAvailable=0;

            try
            {
		file = new File(request.getRealPath(filePath));
		out2 = new FileOutputStream(file);
		out3 = new DataOutputStream(out2);
            }
            catch(Exception e)
            {
		out.println("Could not open destination file - " + filePath);
		out.flush();
		return;
            }

            try
            {
		in = request.getInputStream();
            }
            catch(Exception e)
            {
		out.println("Could not get input stream");
		out.flush();
		return;
            }
            try
            {
		bytesAvailable=request.getContentLength();
            }
            catch(Exception e)
            {
		out.println("Could not get bytes available");
		out.flush();
            	return;
            }

            try
            {
		byte[] theBytes=new byte[bytesAvailable];
		in.read(theBytes);
		out3.write(theBytes,0,bytesAvailable);
            }
            catch(Exception e)
            {
		out.println("Could not get bytes of file");
		out.flush();
		return;
            }
            out3.flush();

            errorMessage="File successfully saved to server";
            //To return HTML errors:
            //errorMessage="HTMLError=http://www.zoomify.com/";

            out.println(errorMessage);
            out.flush();
        
    }

    /**
     * Returns a short description of the servlet.
     *
     * @return a String containing servlet description
     */
    @Override
    public String getServletInfo() {
        return "Zoomify Servlet";
    }// </editor-fold>
    void GenerateError(HttpServletResponse response,String errorString)
    {
        try
 	{
            PrintWriter	out = response.getWriter();
            response.setContentType("text/plain");
            out.println("Error=1&reply_data=" + errorString + "&Usage=file,begin,end,requestType,head");
            out.close();
	}
	catch(Exception e)
	{
	    e.printStackTrace();
            return;
	}
    }

}
