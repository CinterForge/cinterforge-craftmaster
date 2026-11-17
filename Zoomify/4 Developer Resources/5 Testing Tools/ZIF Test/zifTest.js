(function () { var global = (function () { return this; } ).call(); global.Z = {}; })();
var tierCount = 1, tierWs = [], tierHs = [], tierWInTiles = [], tierHInTiles = [],  tierTileCounts = [];
var tierTileOffsetsStart = []; tierTileOffsetsCount = [];  tierTileOffsetLast = [];
var tierTileByteCountsStart = []; tierTileByteCountsCount = []; tierTileByteCountLast = [];
var dispZIFHeader, dispZIFTierData, dispTileOffsetChunkID, dispTileOffsetChunkStart, dispTileOffsetChunkEnd, dispTileOffsetStartInChunk, dispTileByteCountChunkID, dispTileByteCountChunkStart, dispTileByteCountChunkEnd, dispTileByteCountStartInChunk, dispTileOffset, dispTileByteCount;
var CHUNK_SIZE = 1024, OFFSET_CHUNK_SIZE_BYTES = CHUNK_SIZE * 8, BC_CHUNK_SIZE_BYTES = CHUNK_SIZE * 4;
var containerCanvas;



//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
//:::::::::::::::::::::::::::::::::::::::: LOAD HEADER ::::::::::::::::::::::::::::::::::::::
//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::

Z.loadHeader = function () { 
	Z.pageContainer = document.getElementById('myContainer');
	containerCanvas = Z.Utils.createContainerElement('canvas', 'containerCanvas', 'inline-block', 'absolute', 'visible', '256px', '256px', Z.pageContainer.style.left + 'px', Z.pageContainer.style.top + 'px', 'none', '0px', 'transparent none', '0px', '0px', 'normal');
	Z.pageContainer.appendChild(containerCanvas);	
	displayZIFPath = document.getElementById('displayZIFPath');
	Z.imagePath = displayZIFPath.value;
	Z.Utils.detectBrowserFeatures();
	var netConnector = new Z.NetConnector();
	netConnector.loadByteRange(Z.imagePath, 0, 8192, 'header');
}

function parseZIFHeader (data) {
	if (data[0] == 0x49 && data[1] == 0x49 && data[2] == 0x2b && data[3] == 0x00 && data[4] == 0x08 &&  data[5] == 0x00 && data[6] == 0x00 && data[7] == 0x00 && data[8] == 0x10 && data[9] == 0x00 && data[10] == 0x00 && data[11] == 0x00 && data[12] == 0x00 && data[13] == 0x00 && data[14] == 0x00 && data[15] == 0x00) {	
		
		var ifdOffset = Z.Utils.longValue(data, 8); // First IFD.
		var tagCounter = Z.Utils.longValue(data, ifdOffset); // First tag.
		var ifdCounter = 1;
		var tW = 0, tH = 0, iTileCount = 0, iByteCountCount = 0;

		// Parse ZIF header to extract tier and tile values.
		while (ifdOffset != 0) {
			for (var x = 0; x < tagCounter; x++) {
				var itemOffset = ifdOffset + 8 + x * 20;
				var tag = Z.Utils.shortValue(data, itemOffset);

				switch (tag) {
					case 256: // Image width.
						tierWs[ifdCounter - 1] = Z.Utils.intValue(data, itemOffset + 12);
						break;
					case 257: // Image height.
						tierHs[ifdCounter - 1] = Z.Utils.intValue(data, itemOffset + 12);
						break;
					case 322: // Tile width. Assume equal across tiers and equal to tile height in current release.
						tW = Z.Utils.intValue(data, itemOffset + 12);
						break;
					case 323: // Tile height. Assume equal across tiers and equal to tile width in current release.
						tH = Z.Utils.intValue(data, itemOffset + 12);
						break;
					case 324: // Tile offsets. At itemOffset, get start of tile offsets for tier, or of tile itself if only one.
						var itemCount = tierTileOffsetsCount[ifdCounter - 1] = Z.Utils.longValue(data, itemOffset + 4);
						tierTileOffsetsStart[ifdCounter - 1] = Z.Utils.longValue(data, itemOffset + 12);
						iTileCount +=  itemCount;
						break;
					case 325: // Tile byte counts. At itemOffset, get start of tile byte counts for tier, or byte count itself if only one, or two byte counts if two.
						var itemCount = tierTileByteCountsCount[ifdCounter - 1] = Z.Utils.longValue(data, itemOffset + 4);
						if (itemCount == 1) {
							tierTileByteCountsStart[ifdCounter - 1] = Z.Utils.intValue(data, itemOffset + 12);
						} else if (itemCount == 2) {
							tierTileByteCountsStart[ifdCounter - 1] = Z.Utils.intValue(data, itemOffset + 12) + ',' + Z.Utils.intValue(data, itemOffset + 16);
						} else {
							tierTileByteCountsStart[ifdCounter - 1] = Z.Utils.longValue(data, itemOffset + 12);
						}
						iByteCountCount +=  itemCount;
						break;
				}
			}
			ifdOffset = Z.Utils.longValue(data, ifdOffset + tagCounter * 20 + 8);
			tagCounter = Z.Utils.longValue(data, ifdOffset);
			ifdCounter++;
		}
		tierCount = ifdCounter - 1;

		// Invert array orders so that 0 element is thumbnail tier not source tier.
		tierWs.reverse();
		tierHs.reverse();
		tierTileOffsetsCount.reverse();
		tierTileOffsetsStart.reverse();
		tierTileByteCountsCount.reverse();
		tierTileByteCountsStart.reverse();
		
		for (var t = tierCount - 1; t >= 0; t--) {
			tierWInTiles[t] = Math.ceil(tierWs[t] / tW);
			tierHInTiles[t] = Math.ceil(tierHs[t] / tH);
			tierTileCounts[t] = tierWInTiles[t] * tierHInTiles[t];
		}

		dispZIFHeader = document.getElementById('displayZIFHeader');		
		dispZIFHeader.value = 'tierWs: ' + tierWs.toString() + '\n';
		dispZIFHeader.value += 'tierHs: ' + tierHs.toString()  + '\n';
		dispZIFHeader.value +='tierTileOffsetsCount: ' +  tierTileOffsetsCount.toString()  + '\n';
		dispZIFHeader.value += 'tierTileOffsetsStart: ' + tierTileOffsetsStart.toString()  + '\n';
		dispZIFHeader.value += 'tierTileByteCountsCount: ' + tierTileByteCountsCount.toString()  + '\n';
		dispZIFHeader.value += 'tierTileByteCountsStart: ' + tierTileByteCountsStart.toString()  + '\n';

		dispZIFTierData = document.getElementById('displayZIFTierData');		
		dispZIFTierData.value = 'Tier Count: ' + tierCount.toString() + '\n';
		dispZIFTierData.value += 'Columns: ' + tierWInTiles.toString() + '\n';
		dispZIFTierData.value += 'Rows: ' + tierHInTiles.toString() + '\n';
	}
}



//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
//:::::::::::::::::::::::::::::::::::::: LOAD TILE DATA :::::::::::::::::::::::::::::::::::::
//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::

Z.loadTileData = function () {
	Z.Utils.clearCanvas(containerCanvas);
	var t = parseInt(displayTileTier.value, 10);
	var c = parseInt(displayTileColumn.value, 10);
	var r = parseInt(displayTileRow.value, 10);	
	dispTileOffsetChunkID = document.getElementById('displayTileOffsetChunkID');
	dispTileOffsetChunkStart = document.getElementById('displayTileOffsetChunkStart');
	dispTileOffsetChunkEnd = document.getElementById('displayTileOffsetChunkEnd');
	dispTileOffsetStartInChunk = document.getElementById('displayTileOffsetStartInChunk');
	dispTileByteCountChunkID = document.getElementById('displayTileByteCountChunkID');
	dispTileByteCountChunkStart = document.getElementById('displayTileByteCountChunkStart');
	dispTileByteCountChunkEnd = document.getElementById('displayTileByteCountChunkEnd');
	dispTileByteCountStartInChunk = document.getElementById('displayTileByteCountStartInChunk');
	dispTileOffset = document.getElementById('displayTileOffset');
	dispTileByteCount = document.getElementById('displayTileByteCount');
	var index, chunkStart, chunkEnd, thisChunkSize, chunkData;

	if (tierTileOffsetsCount[t] == 1) {
		dispTileOffset.value = tierTileOffsetsStart[t];
	} else {
		var offsetValues = new OffsetChunkValues();		
		var netConnector = new Z.NetConnector();
		netConnector.loadByteRange(Z.imagePath, offsetValues.chunkStart, offsetValues.chunkEnd, 'offset', null, offsetValues.chunkID);
	}

	var bcChunkNumInTier, bcTileRetry;		
	if (tierTileByteCountsCount[t] == 1) {
		dispTileByteCount.value = tierTileByteCountsStart[t];
	} else {
		var bcNumInTier = c + r * tierWInTiles[t];
		if (tierTileByteCountsCount[t] == 2) {
			var bcConcat = tierTileByteCountsStart[t];
			if (bcNumInTier == 0) {
				dispTileByteCount.value = bcConcat.substring(0, bcConcat.indexOf(','));
			} else {
				dispTileByteCount.value = bcConcat.substring(bcConcat.indexOf(',') + 1, bcConcat.length);
			}
		} else {
			var byteCountValues = new ByteCountChunkValues();
			var netConnector = new Z.NetConnector();
			netConnector.loadByteRange(Z.imagePath, byteCountValues.chunkStart, byteCountValues.chunkEnd, 'byteCount', null, byteCountValues.chunkID);
		}
	}
}

function parseZIFOffsetChunk (chunkData, chunkID) {
	var offsetValues = new OffsetChunkValues();
	dispTileOffsetChunkID.value = offsetValues.chunkID;
	dispTileOffsetChunkStart.value = offsetValues.chunkStart;
	dispTileOffsetChunkEnd.value = offsetValues.chunkEnd;
	dispTileOffsetStartInChunk.value = offsetValues.offsetStartInChunk;
	dispTileOffset.value = Z.Utils.longValue(chunkData, offsetValues.offsetStartInChunk);
}

function parseZIFByteCountChunk (chunkData, chunkID) {
	var byteCountValues = new ByteCountChunkValues();
	dispTileByteCountChunkID.value = byteCountValues.chunkID;
	dispTileByteCountChunkStart.value = byteCountValues.chunkStart;
	dispTileByteCountChunkEnd.value = byteCountValues.chunkEnd;
	dispTileByteCountStartInChunk.value = byteCountValues.bcStartInChunk;
	dispTileByteCount.value = Z.Utils.intValue(chunkData, byteCountValues.bcStartInChunk);
}
	
function OffsetChunkValues () {
	var t = parseInt(displayTileTier.value, 10);
	var c = parseInt(displayTileColumn.value, 10);
	var r = parseInt(displayTileRow.value, 10);	
	var offsetNumInTier = c + r * tierWInTiles[t];
	var offsetStartInTier = offsetNumInTier * 8 + tierTileOffsetsStart[t];
	var offsetChunkNumInTier = Math.floor(offsetNumInTier / CHUNK_SIZE);
	var chunkEndTest = offsetChunkNumInTier * CHUNK_SIZE;
	var chunkPastEndTest = chunkEndTest + CHUNK_SIZE;
	var currentChunkSize = (chunkPastEndTest > tierTileCounts[t]) ? (tierTileCounts[t] - chunkEndTest) * 8 : OFFSET_CHUNK_SIZE_BYTES;
	
	this.chunkStart = tierTileOffsetsStart[t] + (offsetChunkNumInTier * OFFSET_CHUNK_SIZE_BYTES);
	this.chunkEnd = this.chunkStart + currentChunkSize;
	this.offsetStartInChunk = offsetStartInTier - this.chunkStart;
	this.chunkID = t.toString() + '-' + offsetChunkNumInTier.toString();
}

function ByteCountChunkValues () {
	var t = parseInt(displayTileTier.value, 10);
	var c = parseInt(displayTileColumn.value, 10);
	var r = parseInt(displayTileRow.value, 10);	
	var bcNumInTier = c + r * tierWInTiles[t];
	var bcStartInTier = bcNumInTier * 4 + tierTileByteCountsStart[t];
	var bcChunkNumInTier = Math.floor(bcNumInTier / CHUNK_SIZE);
	var chunkEndTest = bcChunkNumInTier * CHUNK_SIZE;
	var chunkPastEndTest = chunkEndTest + CHUNK_SIZE;
	var currentChunkSize = (chunkPastEndTest > tierTileCounts[t]) ? (tierTileCounts[t] - chunkEndTest) * 4 : BC_CHUNK_SIZE_BYTES;
	
	this.chunkStart = tierTileByteCountsStart[t] + (bcChunkNumInTier * BC_CHUNK_SIZE_BYTES);
	this.chunkEnd = this.chunkStart + currentChunkSize;
	this.bcStartInChunk = (bcStartInTier - this.chunkStart);
	this.chunkID = t.toString() + '-' + bcChunkNumInTier.toString();
}



//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
//:::::::::::::::::::::::::::::::::::::: LOAD TILE IMAGE ::::::::::::::::::::::::::::::::::::
//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::

Z.loadTileImage = function () {
	Z.Utils.clearCanvas(containerCanvas);
	var t = parseInt(displayTileTier.value, 10);
	var c = parseInt(displayTileColumn.value, 10);
	var r = parseInt(displayTileRow.value, 10);
	var o = parseInt(displayTileOffset.value, 10);
	var b = parseInt(displayTileByteCount.value, 10);
	
	if (Z.Utils.isStrVal(o) && Z.Utils.isStrVal(b)) {
		var tile = new Tile(t, c, r);
		var tileNetConnector = new Z.NetConnector();
		tileNetConnector.loadImage(tile.url, Z.Utils.createCallback(null, onTileLoad, tile), 'image-display', tile);
	} else {
		console.log('Click the buttons in order, please.');
	}
}

function Tile (t, c, r) {
	this.t = t;
	this.c = c;
	this.r = r;
	this.name = t + '-' + c + '-' + r;
	this.image = null;
	this.elmt = null;
	this.style = null;
	this.url = Z.imagePath + '?' + dispTileOffset.value + ','+ dispTileByteCount.value;
}

function parseZIFTileImage (data, tile, target) {
	var src = 'data:image/jpeg;base64,' + Z.Utils.encodeBase64(data);
	var func = Z.Utils.createCallback(null, onTileLoad, tile);
	Z.Utils.createImageElementFromBytes(src, func);
}

function onTileLoad (tile, image) {
	if (tile && image) {
		tile.image = image;
		if (tile.image.width != 0 && tile.image.height != 0) {
			drawTileOnCanvas(containerCanvas, tile);
		}
	}
}

function drawTileOnCanvas (contCan, tile) {
	var containerCtx = contCan.getContext('2d');
	containerCtx.drawImage(tile.image, 0, 0);
}



//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
//::::::::::::::::::::::::::::::::::: NETWORK FUNCTIONS :::::::::::::::::::::::::::::::::
//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::

Z.NetConnector = function () {

	this.loadByteRange = function (filePath, rangeStart, rangeEnd, contentType, tile, chunkID) {
		var rangeData = new Z.Utils.Range(rangeStart, rangeEnd);
		makeNetRequest(filePath, receiveResponse, rangeData, contentType, tile, chunkID);
	}

	this.loadImageByteRange = function (filePath, callback, contentType, tile) {
		var imagePath = filePath.substring(0, filePath.indexOf('?'));
		var rangeStart = parseFloat(filePath.substring(filePath.indexOf('?') + 1, filePath.indexOf(',')));
		var rangeLength = parseFloat(filePath.substring(filePath.indexOf(',') + 1, filePath.length));
		var rangeEnd = rangeStart + rangeLength;
		var rangeData = new Z.Utils.Range(rangeStart, rangeEnd);
		makeNetRequest(imagePath, receiveResponse, rangeData, contentType, tile);
	}

	function makeNetRequest (url, callback, data, contentType, tile, chunkN) {
		var netRequest = createXMLHttpRequest();
		if (!netRequest) {
			console.log('Browser does not support XMLHttpRequest.');
		} else {
			var isAsync = (typeof callback === 'function');
			if (isAsync) {
				var actual = callback;
				var callback = function () { window.setTimeout(Z.Utils.createCallback(null, actual, netRequest), 1); };
				netRequest.onreadystatechange = function () {
					if (netRequest.readyState == 4) {
						netRequest.onreadystatechange = new Function ();
						callback();
					}
				};
			}
			
			try {
				if (typeof data === 'undefined' || data === null) {
					netRequest.open('GET', url, isAsync);
					netRequest.send(null);
					
				} else if (typeof contentType !== 'undefined' && contentType !== null) {
					netRequest.open('GET', url, true);
					netRequest.responseType = 'arraybuffer';

					// Include contentType, tile, and chunk number values to be returned in response.
					Z.Utils.defineObjectProperty(netRequest, 'zType', { value : contentType, writable : false, enumerable : false, configurable : false });
					Z.Utils.defineObjectProperty(netRequest, 'zTile', { value : tile, writable : false, enumerable : false, configurable : false });
					Z.Utils.defineObjectProperty(netRequest, 'zChunkNumber', { value : chunkN, writable : false, enumerable : false, configurable : false });

					// Prevent Safari byte range request response caching.
					if (Z.browser == Z.browsers.SAFARI) {
						netRequest.setRequestHeader('If-Modified-Since', 'Thu, 01 Dec 1994 16:00:00 GMT');
					}

					// Set range header and send request.
					netRequest.setRequestHeader('Range', 'bytes=' + data.start.toString() + '-' + data.end.toString());
					netRequest.send(null);
				}
				
			} catch (e) {		
				netRequestErrorHandler(e, url, contentType);
				netRequest.onreadystatechange = netRequest = null;
			}
		}
	}

	function createXMLHttpRequest () {
		var netReq = null;
		switch (Z.xmlHttpRequestSupport) {
			case 'XMLHttpRequest' :
				netReq = new XMLHttpRequest();
				break;
			case 'Msxml2.XMLHTTP.6.0' :
				netReq = new ActiveXObject('Msxml2.XMLHTTP.6.0');
				break;
			case 'Msxml2.XMLHTTP.3.0' :
				netReq = new ActiveXObject('Msxml2.XMLHTTP.3.0');
				break;
			case 'Microsoft.XMLHTTP' :
				netReq = new ActiveXObject('Microsoft.XMLHTTP');
				break;
		}		
		return netReq;
	}
	
	function netRequestErrorHandler (e, url, contentType) {
		if (url.toUpperCase().indexOf('.ZIF') != -1) {
			console.log('Error loading image: ZIF file data request failed. Request content type: ' + contentType + '.');
		}else if (url.toUpperCase().indexOf('reply_data') != -1) {
			console.log('Error making network request - image offset.');
		} else {
			console.log('Error making network request: possible invalid path or network error.');
		}
	}

	function receiveResponse (xhr) {
		if (!xhr) {
			console.log('Error related to network security.');
		} else if (xhr.status !== 200 && xhr.status !== 0 && xhr.status !== 206) {
			var status = xhr.status;
			var statusText = (status == 404) ? 'Not Found' : xhr.statusText;
			console.log('Error related to network status - range requests and ZIF storage may not be supported: ' + status + ' - ' + statusText);
		} else {
			var doc = null;
			if (xhr.response && xhr.zType) {
				validateBytes(xhr);
			}
		}
	}

	function validateBytes (xhr) {
		var data = new Z.Utils.createUint8Array(xhr.response, 0);			
		if (xhr.zType == 'header') {
			parseZIFHeader(data);
		} else if (xhr.zType == 'offset') {
			parseZIFOffsetChunk(data, xhr.zChunkNumber);
		} else if (xhr.zType == 'byteCount') {
			parseZIFByteCountChunk(data, xhr.zChunkNumber);
		} else if (xhr.zType.substring(0,5) == 'image') {
			parseZIFTileImage(data, xhr.zTile, xhr.zType);
		} else {
			console.log('Error making network request - zif bytes.');
		}
	}

	this.loadImage = function (src, callback, contentType, tile) {
		var func = Z.Utils.createCallback(null, onComplete, callback);
		if  ((typeof tile !== 'undefined' && tile !== null) || contentType == 'navigator') {
			this.loadImageByteRange(src, func, contentType, tile);
		}
		return true;
	}

	function onComplete (callback, src, img) {
		if (typeof callback === 'function') {
			try {
				callback(img);
			} catch (e) {
				console.log(e.name + ' while executing callback: ' + src + ' ' + e.message);
			}
		}
	}
};



//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
//:::::::::::::::::::::::::::::::::::: UTILITY FUNCTIONS :::::::::::::::::::::::::::::::::::
//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::

Z.Utils = {

	clearCanvas : function (canvas) {
		var ctx = canvas.getContext('2d');
		ctx.save();
		ctx.setTransform(1,0,0,1,0,0);
		ctx.clearRect(0,0,ctx.canvas.width,ctx.canvas.height);
		ctx.restore();
	},
	
	detectBrowserFeatures : function () {
		Z.browsers = { UNKNOWN: 0, IE: 1, FIREFOX: 2, SAFARI: 3, CHROME: 4, OPERA: 5 };
		var browser = Z.browsers.UNKNOWN;
		var browserVersion = 0;
		var app = navigator.appName;
		var ver = navigator.appVersion;
		var msInterpolationMode = false;
		var gwkRenderingMode = false;
		var ua = navigator.userAgent.toLowerCase();
		if (app == 'Microsoft Internet Explorer' && !! window.attachEvent && !! window.ActiveXObject) {
			var ieOffset = ua.indexOf('msie');
			browser = Z.browsers.IE;			
			browserVersion = parseFloat(ua.substring(ieOffset + 5, ua.indexOf(';', ieOffset)));
			msInterpolationMode = (typeof document.documentMode !== 'undefined');
		} else if (app == 'Netscape' && ua.indexOf('trident') != -1) {
			browser = Z.browsers.IE;			
			browserVersion = 11;			
		} else if (app == 'Netscape' && !! window.addEventListener) {
			var idxFF = ua.indexOf('firefox');
			var idxSA = ua.indexOf('safari');
			var idxCH = ua.indexOf('chrome');
			if (idxFF >= 0) {
				browser = Z.browsers.FIREFOX;
				browserVersion = parseFloat(ua.substring(idxFF + 8));
			} else if (idxSA >= 0) {
				var slash = ua.substring(0, idxSA).lastIndexOf('/');
				browser = (idxCH >= 0) ? Z.browsers.CHROME : Z.browsers.SAFARI;
				browserVersion = parseFloat(ua.substring(slash + 1, idxSA));
			}
			var testImage = new Image();
			if (testImage.style.getPropertyValue) { gwkRenderingMode = testImage.style.getPropertyValue ('image-rendering'); }
		} else if (app == 'Opera' && !! window.opera && Object.prototype.toString.call(window.opera) == '[object Opera]') {
			browser = Z.browsers.OPERA;
			browserVersion = parseFloat(ver);
		}
		var xmlHttpRequestSupport;
		if (window.ActiveXObject) {
			var arrActiveX = ['Msxml2.XMLHTTP.6.0', 'Msxml2.XMLHTTP.3.0', 'Microsoft.XMLHTTP'];
			for (var i = 0, j = arrActiveX.length; i < j; i++) {
				try {
					netReq = new ActiveXObject(arrActiveX[i]);
					xmlHttpRequestSupport = arrActiveX[i];
					break;
				} catch (e) {
					continue;
				}
			}
		} else if (window.XMLHttpRequest) {
			netReq = new XMLHttpRequest();
			xmlHttpRequestSupport =  'XMLHttpRequest';
		}		
		var responseArraySupported = ('response' in XMLHttpRequest.prototype || 'mozResponseArrayBuffer' in XMLHttpRequest.prototype || 'mozResponse' in XMLHttpRequest.prototype || 'responseArrayBuffer' in XMLHttpRequest.prototype);
		var docElmt = document.documentElement || {};
		var docElmtStyle = docElmt.style || {};
		var cssTransformsSupported = false;
		var cssTransformProperties = ['transform', 'WebkitTransform', 'MozTransform', 'OTransform', 'msTransform'];
		var cssTransformProperty;
		var cssTransformNoUnits;
		while (cssTransformProperty = cssTransformProperties.shift()) {
			if (typeof docElmtStyle[cssTransformProperty] !== 'undefined') {
				cssTransformsSupported = true;
				cssTransformNoUnits = /webkit/i.test(cssTransformProperty);
				break;
			}
		}
		var float32ArraySupported = false;
		try {
			var a = new Float32Array(1);
			float32ArraySupported = true;
		} catch (e) { }
		var uInt8ArraySupported = false;
		try {
			var a = new Uint8Array(1);
			uInt8ArraySupported = true;
		} catch (e) { }
		var definePropertySupported = false;
		if (typeof Object.defineProperty == 'function') {
			try {
				Object.defineProperty({}, 'x', {});
				definePropertySupported = true;
			} catch (e) { }
		}	
		Z.xmlHttpRequestSupport = xmlHttpRequestSupport;
		Z.responseArraySupported = responseArraySupported;
		Z.cssTransformsSupported = cssTransformsSupported;
		Z.cssTransformProperty = cssTransformProperty;
		Z.cssTransformNoUnits = cssTransformNoUnits;	
		Z.float32ArraySupported = float32ArraySupported;
		Z.uInt8ArraySupported = uInt8ArraySupported;
		Z.definePropertySupported = definePropertySupported;
		if (!Z.responseArraySupported) {
			Z.Utils.defineObjectProperty(XMLHttpRequest.prototype, 'response', {
				get: function() { return new VBArray(this.responseBody).toArray(); }
			});
		}
	},

	isStrVal : function (value) {
		return (typeof value !== 'undefined' && value !== null && value !== '' && value !== 'null'); // Final check for 'null' string value added for XML uses.
	},
		
	createCallback : function (object, method) {
		var initialArgs = [];
		for (var i = 2, j = arguments.length; i < j; i++) {
			initialArgs[initialArgs.length] = arguments[i];
		}
		return function () {
			var args = initialArgs.concat([]);
			for (var i = 0, j = arguments.length; i < j; i++) {
				args[args.length] = arguments[i];
			}
			return method.apply(object, args);
		};
	},
	
	createContainerElement : function (tagName, id, display, position, overflow, width, height, left, top, borderStyle, borderWidth, background, margin, padding, whiteSpace, cursor, preventSelect) {
		var emptyContainer = document.createElement(tagName);
		if (this.isStrVal(id)) { emptyContainer.id = id; }
		var ecS = emptyContainer.style;
		ecS.display = (this.isStrVal(display)) ? display : 'inline-block';
 		ecS.position = (this.isStrVal(position)) ? position : 'static';
 		ecS.overflow = (this.isStrVal(overflow)) ? overflow : 'hidden';
 		if (tagName == 'canvas') {
 			if (this.isStrVal(width)) { emptyContainer.setAttribute('width', width); }
 			if (this.isStrVal(height)) { emptyContainer.setAttribute('height', height); }
 		} else {
 			if (this.isStrVal(width)) { ecS.width = width; }
 			if (this.isStrVal(height)) { ecS.height = height; }
 		}
 		if (this.isStrVal(left)) { ecS.left = left; }
 		if (this.isStrVal(top)) { ecS.top = top; }
 		ecS.borderStyle = (this.isStrVal(borderStyle)) ? borderStyle : 'none';
 		ecS.borderWidth = (this.isStrVal(borderWidth)) ? borderWidth : '0px';
 		ecS.borderColor = '#696969';
 		ecS.background = (this.isStrVal(background)) ? background : 'transparent none';
 		ecS.margin = (this.isStrVal(margin)) ? margin : '0px';
 		ecS.padding = (this.isStrVal(padding)) ? padding : '0px';
 		ecS.whiteSpace = (this.isStrVal(whiteSpace)) ? whiteSpace : 'normal';
 		if (this.isStrVal(cursor)) { ecS.cursor = cursor; } // No explicit default assignment.
		return emptyContainer;
	},

	Range : function (start, end) {
		this.start = typeof start === 'number' ? start : 0;
		this.end = typeof end === 'number' ? end : 0;
	},

	arraySubarraySimple : function (start, end) {
		return this.slice(start, end);
	},

	arraySubarray : function (arr, iIndexA, iIndexB ) {
		if (iIndexA < 0) iIndexA = 0;
		if (!iIndexB || iIndexB > arr.length) iIndexB = arr.length;
		if (iIndexA == iIndexB) return [];
		var aReturn = [];
		for (var i = iIndexA; i < iIndexB; i++) {
			aReturn[aReturn.length] = arr[i];
		}
		return aReturn;
	},

	arraySubarrayLen : function (arr, iStart, iLength) {
		if (iStart >= arr.length || (iLength && iLength <= 0)) return [];
		else if (iStart < 0) {
			if (Math.abs(iStart) > arr.length) iStart = 0;
			else iStart = arr.length + iStart;
		}
		if (!iLength || iLength + iStart > arr.length) iLength = arr.length - iStart;
		var aReturn = [];
		for (var i = iStart; i < iStart + iLength; i++) {
			aReturn[aReturn.length] = arr[i];
		}
		return aReturn;
	},
	
	intValue : function (array, offset) {
		return (array[offset] + (array[offset + 1] << 8) | (array[offset + 2] << 16)) + (array[offset + 3] * 16777216);
	},

	longValue : function (array, offset) {
		var value = (array[offset] + (array[offset + 1] << 8) | (array[offset + 2] << 16)) + (array[offset + 3] * 16777216);
		if (array[offset + 4] != 0) { value = value + array[offset + 4] * 4294967296; }
		return value;
	},
	
	shortValue : function (array, offset) {
		return array[offset] + (array[offset + 1] << 8);
	},

	createUint8Array : function (array, offset) {
		if (Z.uInt8ArraySupported) {
			return new Uint8Array(array, offset);
		} else {
			return new Z.Utils.TypedArray(array, offset);
		}
	},

	TypedArray : function (arg1) {
		var result;
		if (typeof arg1 === 'number') {
			result = new Array(arg1);
			for (var i = 0; i < arg1; ++i) {
				result[i] = 0;
			}
		} else {
			result = arg1.slice(0);
		}
		result.subarray = Z.Utils.arraySubarraySimple;
		result.buffer = result;
		result.byteLength = result.length;
		result.set = Z.Utils.setSimple;
		if (typeof arg1 === 'object' && arg1.buffer) {
			result.buffer = arg1.buffer;
		}
		return result;
	},

	setSimple : function (array, offset) {
		if (arguments.length < 2) { offset = 0; }
		for (var i = 0, n = array.length; i < n; ++i, ++offset) {
			this[offset] = array[i] & 0xFF;
		}
	},

	encodeBase64 : function (data) {
		var b64 = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/=';
		var o1, o2, o3, h1, h2, h3, h4, bits, i = 0, ac = 0, enc = '', tmp_arr = [];
		if (!data) { return data; }

		do {
		    o1 = data[i++];
		    o2 = data[i++];
		    o3 = data[i++];
		    bits = o1 << 16 | o2 << 8 | o3;
		    h1 = bits >> 18 & 0x3f;
		    h2 = bits >> 12 & 0x3f;
		    h3 = bits >> 6 & 0x3f;
		    h4 = bits & 0x3f;

		    tmp_arr[ac++] = b64.charAt(h1) + b64.charAt(h2) + b64.charAt(h3) + b64.charAt(h4);
		} while (i < data.length);

		enc = tmp_arr.join('');
		var r = data.length % 3;
		return (r ? enc.slice(0, r - 3) : enc) + '==='.slice(r || 3);
	},
	
	defineObjectProperty : function (obj, name, def) {
		if (Z.definePropertySupported) {
			Object.defineProperty(obj, name, def);			
		} else {
			delete obj[name];
			if ('get' in def) { obj.__defineGetter__(name, def['get']); }
			if ('set' in def) { obj.__defineSetter__(name, def['set']); }
			if ('value' in def) {
				obj.__defineSetter__(name, function objectDefinePropertySetter(value) {
					this.__defineGetter__(name, function objectDefinePropertyGetter() {
						return value;
					});
					return value;
				});
				obj[name] = def.value;
			}
		}
	},
	
	createImageElementFromBytes : function (src, callback) {
		var image = new Image();
		var timeout = null;

		var timeoutFunc = function () {
			console.log('Image timed out'); 
			complete(false);
		};

		function complete (result) {
			image.onload = null;
			image.onabort = null;
			image.onerror = null;
			if (timeout) { window.clearTimeout(timeout); }
			window.setTimeout(function () { callback(image); }, 1);
		};

		var successFunction = function () { complete(true); };
		var errorFunction = function () { complete(false); };
		image.onload = successFunction;
		image.onabort = errorFunction;
		image.onerror = errorFunction;
		timeout = window.setTimeout(timeoutFunc, 30000);
		image.src = src;
	}
	
};