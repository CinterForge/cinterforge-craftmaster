<%
	lngTotalBytes = Request.TotalBytes
	skinData = Request.BinaryRead(lngTotalBytes)
	thumbName=Request.queryString("file")

	fullPath = server.mappath(thumbName )


	Response.write "File:" & thumbName
	'Response.write "Stuff"

	Dim objFSO, objFSOFile
	Dim lngLoop
	Set objFSO = Server.CreateObject("Scripting.FileSystemObject")
	Set objFSOFile = objFSO.CreateTextFile( fullPath )

	For lngLoop = 1 to LenB(skinData)
		objFSOFile.Write Chr(AscB(MidB(skinData, lngLoop, 1)))
	Next
	objFSOFile.Close
%>
