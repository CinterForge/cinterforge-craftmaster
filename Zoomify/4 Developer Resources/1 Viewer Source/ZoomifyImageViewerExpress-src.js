/**::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
@license Zoomify Image Viewer Express v2.8, Copyright Zoomify, Inc., 1999-2014. All rights reserved.
You may use this file on private and public websites, for personal and commercial purposes, with 
or without modifications, so long as this notice is included. Redistribution via other means is not 
permitted without prior permission. Additional terms apply. For complete license terms please see 
the Zoomify License Agreement in this product and on the Zoomify website at www.zoomify.com.
::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
*/

/* 
The functions below are listed in groups in the following order: Initialization, ZoomifyImageViewer,
ZoomifyViewport, ZoomifyToolbar, ZoomifyNavigator, NetConnector, and Utils.  Within each
group the functions appear in the order in which they are first called.  Each group serves as a
component with its own global variables and functions for sizing, positioning, and interaction.
Shared variables global at the scope of the Zoomify Image Viewer are declared in a single 'Z'
object which provides easy access while preventing naming conflicts with other code sources.
*/


(function () {
	// Declare global-to-page object to contain global-to-viewer elements.
	var global = (function () { return this; } ).call();
	global.Z = {};
})();

// Debug Option: For trapping errors in Safari on Windows.
//window.onerror = function (error) { alert(error); };



//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
//:::::::::::::::::::::::::::::::::: INIT FUNCTIONS :::::::::::::::::::::::::::::::::
//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::

Z.showImage = function (containerID, imagePath, optionalParams) {
	if (!Z.showImage.done) {		
		// Ensure full initialization occurs only on first call to showImage.
		Z.showImage.done = true;

		// Ensure needed browser functions exist.
		Z.Utils.addCrossBrowserMethods();
		Z.Utils.addCrossBrowserEvents();

		// Declare all global variables in one global object and get web page parameters.
		Z.Utils.declareGlobals();
		Z.pageContainerID = containerID;
		
		// Setting of callbacks and permission function implemented as function of Viewer for early and global support.
		Z.setCallback = function (callbackEvent, callbackFunction) {
			var index = Z.Utils.arrayIndexOfObjectTwoValues(Z.callbacks, 'callbackEvent', callbackEvent, null, 'callbackFunction', callbackFunction);
			if (index == -1) { index = Z.callbacks.length; }
			Z.callbacks[index] = { callbackEvent:callbackEvent, callbackFunction:callbackFunction };
		}
		
		// Debug options: 
		//Z.setCallback('viewUpdateComplete', function () { console.log('View update complete!'); } );
		//Z.setCallback('labelCreatedGetInternalID', function () { console.log('Label created!'); } );
				
		Z.setEditPermissionFunction = function (permissionFunction) {
			Z.externalEditPermissionFunction = permissionFunction;
			// Debug option: Z.setEditPermissionFunction(function () { return true; } );
			// Debug option: Z.setEditPermissionFunction(function () { return false; } );
			// Debub option: Z.setEditPermissionFunction(function () { console.log('asking'); } );
		}		
		
		Z.clearCallback = function (callbackEvent, callbackFunction) {
			var index = Z.Utils.arrayIndexOfObjectTwoValues(Z.callbacks, 'callbackEvent', callbackEvent, null, 'callbackFunction', callbackFunction);
			if (index != -1) { Z.callbacks = Z.Utils.arraySplice(Z.callbacks, index, 1); }
		}
		
		if (typeof imagePath !== 'undefined' && imagePath !== null) {
			Z.imagePath = Z.Utils.stringRemoveTrailingSlashCharacters(imagePath);
		} else {
			Z.imagePath = null;
		}
		if (typeof optionalParams !== 'undefined') {
			if (typeof optionalParams === 'string') {
				// For optional parameters passed as strings, various escaping alternatives handled here for '&' concatenation delimiter: 
				// \u0026 handled by browser, %26 handled by unescape (deprecated), &#38; and &#038; and &amp; handled by function stringUnescapeAmpersandCharacters.
				var optionalParamsUnescaped = unescape(optionalParams);
				var optionalParamsFullyUnescaped = Z.Utils.stringUnescapeAmpersandCharacters(optionalParamsUnescaped);
				Z.parameters = Z.Utils.parseParameters(optionalParamsFullyUnescaped);
			} else {
				// For optional parameters passed as objects, above escape handling not required.
				Z.parameters = Z.Utils.parseParameters(optionalParams);
			}
			
			// Debug options: 
			// console.log('optionalParamsRaw: ' + optionalParams);
			// console.log('optionalParamsUnescaped: ' + optionalParamsUnescaped);
			// console.log('optionalParamsFullyUnescaped: ' + optionalParamsFullyUnescaped);
			// console.log('Z.parameters: ' + Z.parameters);
		}

		// Initialize on content load rather than full page load if supported by browser.
		// If showImage called by user interaction after page is loaded, call initialize() directly.
		if (document.readyState != 'complete') {
			Z.Utils.addEventListener(document, 'DOMContentLoaded', Z.initialize);
			Z.Utils.addEventListener(window, 'load', Z.initialize);
		} else {
			Z.initialize();
		}
	} else {
		// Re-declare all global variables to clear, and re-get web page parameters.
		Z.Utils.declareGlobals();
		Z.pageContainerID = containerID;
		if (typeof imagePath !== 'undefined' && imagePath !== null) {
			Z.imagePath = Z.Utils.stringRemoveTrailingSlashCharacters(imagePath);
		} else {
			Z.imagePath = null;
		}
		if (typeof optionalParams !== 'undefined') { Z.parameters = Z.Utils.parseParameters(optionalParams); }

		// Re-initialize to apply new parameters.
		Z.initialize();
	}
};

Z.initialize = function () {
	// Ensure showImage called only once during page load.
	Z.Utils.removeEventListener(document, 'DOMContentLoaded', Z.initialize);
	Z.Utils.removeEventListener(window, 'load', Z.initialize);

	// Get browser, parse web page parameters, and create Zoomify Viewer.
	Z.Utils.detectBrowserFeatures();	
	Z.Utils.setParameters(Z.parameters);
	Z.Viewer = new Z.ZoomifyImageViewer();
	Z.Viewer.configureViewer();
};



//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
//::::::::::::::::::::::::::::::::::::: VIEWER FUNCTIONS ::::::::::::::::::::::::::::::::::
//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::

Z.ZoomifyImageViewer = function () {
	var self = this;
	var isInitialized = false;
	
	// Create Viewer display area as application environment for Viewport, Toolbar and Navigator.
	Z.ViewerDisplay = Z.Utils.createContainerElement('div', 'ViewerDisplay', 'inline-block', 'relative', 'hidden', '100%', '100%', '0px', '0px', 'none', '0px', 'transparent none', '0px', '0px', 'normal', 'pointer');
	Z.pageContainer = document.getElementById(Z.pageContainerID);
	var containerS = Z.Utils.getElementStyle(Z.pageContainer);
	
	// Prevent selection of elements within Viewer, not including annotation panel text.
	Z.ViewerDisplay.style['-webkit-touch-callout'] = 'none';
	Z.ViewerDisplay.style['-moz-user-select'] = 'none';
	//Z.ViewerDisplay.style['-moz-user-select'] = '-moz-none'; // Pre Firefox v31
	Z.ViewerDisplay.style['-khtml-user-select'] = 'none';
	Z.ViewerDisplay.style['-webkit-user-select'] = 'none';
	Z.ViewerDisplay.style['-ms-user-select'] = 'none';
	Z.ViewerDisplay.style['-o-user-select'] = 'none';
	Z.ViewerDisplay.style['user-select'] = 'none';
	
	// Get container dimensions. Handle standard size values, percents, non-numerics, and non-standard percents.
	Z.viewerW = parseFloat(containerS.width);
	Z.viewerH = parseFloat(containerS.height);	
	if (containerS.width.indexOf('%') != -1) { Z.viewerW = parseFloat(Z.Utils.getElementStyleProperty(Z.pageContainer, 'width')); }
	if (containerS.height.indexOf('%') != -1) { Z.viewerH = parseFloat(Z.Utils.getElementStyleProperty(Z.pageContainer, 'height')); }
	if (isNaN(Z.viewerW)) { Z.viewerW = Z.ViewerDisplay.clientWidth; }
	if (isNaN(Z.viewerH)) { Z.viewerH = Z.ViewerDisplay.clientHeight; }
	if (Z.viewerW == 0 || Z.viewerH == 0) {
		winDimensions = Z.Utils.getWindowSize();
		if (Z.viewerW == 0) {
			Z.pageContainer.parentNode.style.width = winDimensions.x + 'px';
			Z.viewerW = Z.pageContainer.clientWidth;
		}
		if (Z.viewerH == 0) {
			Z.pageContainer.parentNode.style.height = winDimensions.y + 'px';
			Z.viewerH = Z.pageContainer.clientHeight;
		}
	}
	
	Z.pageContainer.innerHTML = '';
	Z.pageContainer.appendChild(Z.ViewerDisplay);
	
	// Declare viewer variables for mousewheel support.
	var mouseWheelCompleteDuration = parseInt(Z.Utils.getResource('DEFAULT_MOUSEWHEELCOMPLETEDURATION'), 10);
	var mouseWheelCompleteTimer;

	// Create Viewport.
	this.configureViewer = function () { 
		
		// Set callback to execute on initialization of only Viewport or last Viewport.
		var initCallback = 'viewportInitialized';
		function viewerInitCallback () {
			Z.clearCallback(initCallback, viewerInitCallback);
			initializeViewerEventListeners();
			setInitialized(true);
			self.configureComponents(Z.viewportCurrent);
		}
		Z.setCallback(initCallback, viewerInitCallback);
				
		Z.Viewport = new Z.ZoomifyViewport();
		Z.viewportCurrent = Z.Viewport;		
	}
	
	// Create Toolbar and Navigator
	this.configureComponents = function (viewport) {
		if (Z.toolbarVisible > 0 && !Z.Toolbar) {
			Z.Toolbar = new Z.ZoomifyToolbar(viewport);
		}
		if (Z.navigatorVisible > 0 && !Z.Navigator) {
			Z.Navigator = new Z.ZoomifyNavigator(viewport);
			if (Z.Navigator) { Z.Navigator.validateNavigatorGlobals(); }
		}
	}
	
	this.setSizeAndPosition = function (width, height, left, top, update) {
		Z.viewerW = width;
		Z.viewerH = height;
		Z.ViewerDisplay.style.width = width + 'px';
		Z.ViewerDisplay.style.height = height + 'px';
		if (Z.Viewport && Z.Viewport.getInitialized()) { Z.Viewport.setSizeAndPosition(width, height, left, top); }
		var toolbarTop = (Z.toolbarPosition == 1) ? height - Z.toolbarH : 0;
		if (Z.ToolbarDisplay && Z.Toolbar.getInitialized()) {
			Z.Toolbar.setSizeAndPosition(width, null, null, toolbarTop);
			if (Z.toolbarAutoShowHide) { Z.Toolbar.show(true); }
		}
		if (Z.NavigatorDisplay && Z.Navigator.getInitialized()) {
			Z.Navigator.setSizeAndPosition(null, null, left, top, Z.navigatorFit);
			if (Z.navigatorVisible > 1) { Z.Navigator.setVisibility(true); }
		}
		if (update) { Z.Viewport.updateView(true); }
	}

	function setInitialized (initialized) {
		isInitialized = initialized;
		if (initialized && Z.Viewport && Z.Viewport.getInitialized() && Z.Toolbar && Z.Toolbar.getInitialized() && Z.Navigator && Z.Navigator.getInitialized()) {
			Z.Utils.validateCallback('viewerInitialized');
		}
	}
	
	
	
	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
	//::::::::::::::::::::::::::::::::::::: EVENT FUNCTIONS ::::::::::::::::::::::::::::::::::::
	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
	
	// Handle keyboard, mouse, mousewheel, and touch events that are not Viewport-specific.
	// Mousewheel handler added here plus DOMMouseScroll added in addEventListener function.
	function initializeViewerEventListeners () {
		self.initializeViewerKeyEventListeners(true);
		Z.Utils.addEventListener(Z.ViewerDisplay, 'mouseover', viewerEventsHandler);
		Z.Utils.addEventListener(Z.ViewerDisplay, 'mouseout', viewerEventsHandler);
		Z.Utils.addEventListener(Z.ViewerDisplay, 'mousemove', Z.Utils.preventDefault);
		// DEV NOTE: the following line prevents click-drag out of Viewer from selecting external text 
		// in Safari, however, it disables all lists (hotspot, tour, slide, label). Working on an alternative approach.
		//Z.Utils.addEventListener(Z.ViewerDisplay, 'mousedown', Z.Utils.preventDefault);	
		Z.Utils.addEventListener(Z.ViewerDisplay, 'mousewheel', viewerEventsHandler);
		Z.Utils.addEventListener(Z.ViewerDisplay, 'mousewheel', Z.Utils.preventDefault);
		initializeOrientationChangeHandler();
		//Z.Utils.addEventListener(document, 'onresize', viewerEventsHandler);
	}
	
	// The following handler assignment approach is necessary for iOS to properly respond. The test for a necessary 
	// delay is required because Safari does not have access to the body tag when JavaScript in the head tag is loading.
	function initializeOrientationChangeHandler () {
		if (document.getElementsByTagName('body')) {
			document.getElementsByTagName('body')[0].onorientationchange = orientationChangeHandler;
		} else {
			var bodyOrientationHandlerTimer = window.setTimeout(initializeOrientationChangeHandler, 100);
		}	
	}
	
	function orientationChangeHandler (event) {
		if (Z.interactivityOff) { return; }
		if (Z.fullView) {
			if (Z.ToolbarDisplay && Z.toolbarAutoShowHide) { Z.Toolbar.show(false); }
			if (Z.NavigatorDisplay && Z.navigatorVisible > 1) { Z.Navigator.setVisibility(false); }
			if (Z.Toolbar && Z.annotations && Z.annotationPanelVisible > 1) { Z.Toolbar.setVisibilityAnnotationPanel(false); }
			if (Z.Viewport) { 
				Z.Viewport.toggleFullViewMode(false);
				Z.Viewport.toggleFullViewMode(true);
			}
			if (Z.Toolbar && Z.annotations && Z.annotationPanelVisible > 1) { Z.Toolbar.setVisibilityAnnotationPanel(true); }
			if (Z.NavigatorDisplay && Z.navigatorVisible > 1) { Z.Navigator.setVisibility(true); }
			if (Z.ToolbarDisplay && Z.toolbarAutoShowHide) { Z.Toolbar.show(true); }
		}
	}
	
	this.initializeViewerKeyEventListeners = function (enable) {
		if (enable) {
			Z.Utils.addEventListener(document, 'keydown', keyEventsHandler);
			Z.Utils.addEventListener(document, 'keyup', keyEventsHandler);
		} else {
			Z.Utils.removeEventListener(document, 'keydown', keyEventsHandler);
			Z.Utils.removeEventListener(document, 'keyup', keyEventsHandler);
		}
	}	
	
	function keyEventsHandler (event) {
		// Disallow keyboard control if parameters require or if focus is on text field, in Viewer (annotation panel) or in page.
		if (Z.interactivityOff || !Z.keys || document.activeElement.tagName == 'INPUT' || document.activeElement.tagName == 'TEXTAREA') {
			return;
		}
		
		var event = Z.Utils.event(event);
		
		// Prevent conflicting zoom-and-pan function calls. Must not react to alt key release
		// in order to support alt-click zoom-to-100 and alt-dbl-click zoom-to-zoom-to-fit features.
		if (event.keyCode != 18 && !event.altKey) { 
			Z.viewportCurrent.zoomAndPanAllStop(true, true);
			if (Z.maskingSelection) { Z.viewportCurrent.clearLabelMask(); }
		}
		
		// Handle key events.
		if (event) {				
			var eventType = event.type;
			var kc = event.keyCode;
			if (eventType == 'keydown') {
				switch (kc) {
					case 90: // z
						Z.viewportCurrent.zoom('out');
						break;
					case 17: // control
						Z.viewportCurrent.zoom('out');
						break;
					case 65: // a
						Z.viewportCurrent.zoom('in');
						break;
					case 16: // shift
						Z.viewportCurrent.zoom('in');
						break;
					case 37: // left arrow
						Z.viewportCurrent.pan('left');
						break;
					case 38: // up arrow
						Z.viewportCurrent.pan('up');
						break;
					case 40: // down arrow
						Z.viewportCurrent.pan('down');
						break;
					case 39: // right arrow
						Z.viewportCurrent.pan('right');
						break;
					case 27: // escape
						if (!Z.fullView) {
							Z.viewportCurrent.reset();
						} else {
							Z.viewportCurrent.toggleFullViewMode(false);
						}
						break;
					case 190: // '>' ('.')
						if (Z.rotationVisible) { Z.viewportCurrent.rotateClockwise(); }
						break;				
					case 188: // '<'  (',')
						if (Z.rotationVisible) { Z.viewportCurrent.rotateCounterwise(); }
						break;
						
					case 33: // page up
						self.viewportNext();
						break;
					case 34: // page down
						self.viewportPrior();
						break;
				}	
				
			} else if (eventType == 'keyup') {
				if (kc == 90 || kc == 17 || kc == 65 || kc == 16) {  // z, ctrl, a, and shift keys
					Z.viewportCurrent.zoom('stop');
				} else if (kc == 37 || kc == 39) {  // left and right arrow keys
					Z.viewportCurrent.pan('horizontalStop');
				} else if (kc == 38 || kc == 40) {  // up and down arrow keys
					Z.viewportCurrent.pan('verticalStop');
				}
			}
		}
	}
		
	this.initializeViewerKeyDefaultListeners = function (enable) {
		if (enable) {
			Z.Utils.addEventListener(document, 'keydown', Z.Utils.preventDefault);
			Z.Utils.addEventListener(document, 'keyup', Z.Utils.preventDefault);
		} else {
			Z.Utils.removeEventListener(document, 'keydown', Z.Utils.preventDefault);
			Z.Utils.removeEventListener(document, 'keyup', Z.Utils.preventDefault);
		}
	}

	function viewerEventsHandler (event) {
		// Handle all display events in this central event broker.
		var event = Z.Utils.event(event);
		var eventType = event.type;			
		if (event && eventType) {
			var isRightMouseBtn = Z.Utils.isRightMouseButton(event);
			var isAltKey = event.altKey;
	
			// Prevent unwanted effects: interactivity or mouse-panning if parameters specify, zoom on right-click, and page dragging in touch contexts.
			if ((eventType != 'mouseover' && eventType != 'mouseout' && Z.interactivityOff) 
				|| (eventType == 'mousedown' && (Z.interactivityOff || (Z.coordinatesVisible && isAltKey)))
				|| isRightMouseBtn) { return; }
			if (Z.touchSupport && !Z.clickZoomAndPanBlock && eventType != 'touchmove' && eventType != 'gesturechange') { 
				event.preventDefault();
			}
		
			// Handle event resetting.
			switch(eventType) {
				case 'mouseover' :
					// Prevent page scrolling using arrow keys. Also implemented in text element blur handler.
					if (!Z.fullView && document.activeElement.tagName != 'TEXTAREA') {
						Z.Viewer.initializeViewerKeyDefaultListeners(true);
					}
					break;				
				case 'mouseout' :
					// Disable prevention of page scrolling due to arrow keys. Also occurs in text element focus handler.
					Z.Viewer.initializeViewerKeyDefaultListeners(false);
					// Alternative implementation: disable key interaction if mouse is not over viewer.
					//Z.Viewer.initializeViewerKeyEventListeners(false);
					break;
			}
			
			// Handle event actions.
			viewerEventsManager(event);
			
			if (eventType == 'mousedown' || eventType == 'mousemove') { return false; }
		}
	}
	
	function viewerEventsManager (event) {
		var event = Z.Utils.event(event);
		var eventType = event.type;			
		if (event && eventType) {
			
			var touch, target, relatedTarget, mPt;
			target = Z.Utils.target(event);
			relatedTarget = Z.Utils.relatedTarget(event);
			mPt = Z.Utils.getMousePosition(event);
					
			// Standardize Firefox mouse wheel event.
			if (eventType == 'DOMMouseScroll') { eventType = 'mousewheel'; }
					
			// Implement actions.
			switch(eventType) {
				case 'mouseover' :
					// Block if moving within viewer display or subelements.
					var targetIsInViewer = Z.Utils.nodeIsInViewer(target);
					var relatedTargetIsInViewer = Z.Utils.nodeIsInViewer(relatedTarget);
					if (!(targetIsInViewer && relatedTargetIsInViewer)) {
						// Mouse-over bubbles from navigator or toolbar blocked by stop propagation handlers. Mouse-overs not
						// needed on return from outside viewer as components would be hidden if toolbar mode enables hiding.
						if (Z.ToolbarDisplay && Z.toolbarAutoShowHide) { Z.Toolbar.show(true); }
						if (Z.NavigatorDisplay && Z.navigatorVisible > 1) { Z.Navigator.setVisibility(true); }
						Z.mouseOutDownPoint = null;
					}				
					break;
					
				case 'mouseout' :
					var targetIsInViewer = Z.Utils.nodeIsInViewer(target);
					var relatedTargetIsInViewer = Z.Utils.nodeIsInViewer(relatedTarget);
					var listNavigation = (target == '[object HTMLSelectElement]' || target == '[object HTMLOptionElement]' || relatedTarget == '[object HTMLSelectElement]' || relatedTarget == '[object HTMLOptionElement]');

					// Block if moving within viewer display or subelements.
					if (!(targetIsInViewer && relatedTargetIsInViewer) && !listNavigation) {

						if (!Z.mouseIsDown) {
							if (Z.ToolbarDisplay && Z.toolbarAutoShowHide) { Z.Toolbar.show(false); }
							if (Z.NavigatorDisplay && Z.navigatorVisible > 1) { Z.Navigator.setVisibility(false); }
						} else {
							Z.mouseOutDownPoint = new Z.Utils.Point(mPt.x, mPt.y);
						}
					}
					break;	
					
				case 'mousewheel' :				
					// Firefox 'DOMMouseScroll' mouse wheel event standardized at beginning of this 
					// function to unify handling under this 'mousewheel' case.
					var syncSlider = false, syncNav = false;
					if (!mouseWheelCompleteTimer) {
						mouseWheelCompleteTimer = window.setTimeout(mouseWheelCompleteHandler, mouseWheelCompleteDuration);
					}

					// Convert mouse wheel motion to zoom step in or out.					
					var delta = Math.max(-1, Math.min(1, (event.wheelDelta || -event.detail)));
					Z.viewportCurrent.mouseWheelHandler(delta);
					break;
			}
		}
	}

	function mouseWheelCompleteHandler (event) {
		if (mouseWheelCompleteTimer) {
			window.clearTimeout(mouseWheelCompleteTimer);
			mouseWheelCompleteTimer = null;
			Z.zooming = 'stop';
			Z.viewportCurrent.updateView();
		}
	}
};
	
	

//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
//:::::::::::::::::::::::::::::::::: VIEWPORT FUNCTIONS ::::::::::::::::::::::::::::::::::
//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::

Z.ZoomifyViewport = function (vpID, vpImgPath, vpAnnotPath) {
	
	var viewportID = 0;
	if (typeof vpID !== "undefined" && vpID !== null) { viewportID = vpID; }
	
	var imagePath;
	if (typeof vpImgPath !== "undefined" && vpImgPath !== null) {
		imagePath = vpImgPath;
	} else {
		imagePath = Z.imagePath;
	}

	
	
	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
	//:::::::::::::::::::::::::::::::::::::: INIT FUNCTIONS ::::::::::::::::::::::::::::::::::::::
	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::

	// Declare variables for viewport internal self-reference and for initialization completion.
	var self = this;
	var isInitialized = false;
	var annotationsLoaded = false;
	var isInitializedAnnotationPanel = false;

	// Set viewport constants and static variables from value in Zoomify Image Folder 'ImageProperties.xml' file or Zoomify Image File (PFF) header.
	var IMAGE_VERSION = -1;
	var HEADER_SIZE = 0
	var HEADER_SIZE_TOTAL = 0;
	var CHUNK_SIZE = parseInt(Z.Utils.getResource('DEFAULT_CHUNKSIZE'), 10);
	var OFFSET_CHUNK_SIZE_BYTES = CHUNK_SIZE * 8;
	var BC_CHUNK_SIZE_BYTES = CHUNK_SIZE * 4;
	var TILE_COUNT = 0;
	var TILES_PER_FOLDER = 256;
	var TILE_WIDTH = parseInt(Z.Utils.getResource('DEFAULT_TILEW'), 10);
	var TILE_HEIGHT = parseInt(Z.Utils.getResource('DEFAULT_TILEH'), 10);

	// Set other defaults and calculate other constants.
	var TIERS_SCALE_UP_MAX = parseFloat(Z.Utils.getResource('DEFAULT_TIERSMAXSCALEUP'));
	var TIERS_SCALE_DOWN_MAX = TIERS_SCALE_UP_MAX / 2;
	var TILES_CACHE_MAX = parseInt(Z.Utils.getResource('DEFAULT_TILESMAXCACHE'), 10);
	var tlbrOffset = (Z.toolbarVisible == 1) ? Z.toolbarH : 0;

	// Declare variables for viewport displays.
	var oversizeDisplay, oD, oS;
	var viewportContainer, cD, cS;
	var viewportBackfillDisplay, bD, bS, bCtx;
	var viewportDisplay, vD, vS, vCtx;
	var transitionCanvas, tC, tS, tCtx;
	var lastPtX, lastPtY;		

	// Create backfill and viewport displays within container that can be dragged. Scaling occurs in display canvases directly or in tiles if in non-canvas browser.
	createDisplays(viewportID);
		
	// Declare variables and lists for viewport tiers and tiles.
	var tierCount = 1, tierCurrent = 0, tierBackfill = 0;
	var tierBackfillDynamic = false, tierBackfillOversize = 0, tierChanged = false;
	var tierScale, tierScalePrior, tierBackfillScale, tierBackfillOversizeScale;
	var tierWs = [], tierHs = [], tierWInTiles = [], tierHInTiles = [],  tierTileCounts = [];
	var tierTileOffsetsStart = []; tierTileOffsetsCount = [];  tierTileOffsetChunks = []; tierTileOffsetLast = [];  // ZIF support.
	var tierTileByteCountsStart = []; tierTileByteCountsCount = []; tierTileByteCountChunks = []; tierTileByteCountLast = [];  // ZIF support.
	var tilesDisplayingNames = [], tilesLoadingNames = [];
	var tilesInView = [], tilesInViewNames = [], tilesCached = [], tilesCachedNames = [], tilesCachedInView = [], tilesCachedInViewNames = [];
	var tilesToDisplay, tilesInCache, tilesRequested, tilesLoaded, tilesDisplayed, tilesWaiting, tilesTimeElapsed, tileLoadsPerSecond;
	var validateViewTimer = null, validateViewRetryCounter = 0;
	var validateViewRetryLimit = parseInt(Z.Utils.getResource('DEFAULT_VALIDATEVIEWRETRYLIMIT'), 10);
	var validateViewDelay = parseInt(Z.Utils.getResource('DEFAULT_VALIDATEVIEWRETRYDELAY'), 10);
	var tilesBackfillCached = [], tilesBackfillCachedNames = [];
	var offsetChunks = [], offsetChunkBegins = [], tilesRetryNames = [], tilesRetryNamesChunks = [], tilesRetry = [], tilesBackfillRetryNames = []; // Support for Zoomify Image File storage (PFF).
	var tilesToLoadTotal = 0, tilesLoadingNamesLength = 0;
	var tileNetConnector = new Z.NetConnector();

	// Declare and set backfill threshold variables.
	var backfillTreshold3 = parseInt(Z.Utils.getResource('DEFAULT_BACKFILLTHRESHOLD3'), 10);
	var backfillDynamicAdjust = parseInt(Z.Utils.getResource('DEFAULT_BACKFILLDYNAMICADJUST'), 10);
	var backfillTreshold2 = parseInt(Z.Utils.getResource('DEFAULT_BACKFILLTHRESHOLD2'), 10);
	var backfillChoice2 = parseInt(Z.Utils.getResource('DEFAULT_BACKFILLCHOICE2'), 10);
	var tierBackfillOversize = backfillChoice2;
	var backfillTreshold1 = parseInt(Z.Utils.getResource('DEFAULT_BACKFILLTHRESHOLD1'), 10);
	var backfillChoice1 = parseInt(Z.Utils.getResource('DEFAULT_BACKFILLCHOICE1'), 10);
	var backfillChoice0 = parseInt(Z.Utils.getResource('DEFAULT_BACKFILLCHOICE0'), 10);
	var backfillTresholdCached0 = null, backfillTresholdCached1 = null, backfillTresholdCached2 = null;
	
	// Declare variables for tile caching area and viewport.
	var PAN_BUFFER = parseFloat(Z.Utils.getResource('DEFAULT_PANBUFFER'), 10);
	var BACKFILL_BUFFER = parseFloat(Z.Utils.getResource('DEFAULT_BACKFILLBUFFER'), 10);
	var viewW, viewH, viewL, viewT;
	var displayW, displayH, displayCtrX, displayCtrY, displayL, displayR, displayT, displayB;
	var backfillW, backfillH, backfillCtrX, backfillCtrY, backfillL, backfillT;
	
	// Set initial values for tile selection and caching areas.
	viewW = Z.viewerW;
	viewH = Z.viewerH;
	viewL = viewT = 0;

	// Reset viewport height and top if toolbar visible and static (no hide/show or show/hide).
	viewH -= tlbrOffset;
	if (Z.toolbarPosition == 0) { viewT += tlbrOffset; }

	// Declare variables for viewport mouse support.
	var clickTimer = null;
	var dragPtStart, dragPtCurrent;

	// Declare variable for gesture support.
	var gestureInterval = null, gestureIntervalPercent = null, wasGesturing = false;
	var GESTURE_TEST_DURATION = parseInt(Z.Utils.getResource('DEFAULT_GESTURETESTDURATION'), 10);

	// Declare viewport variables for continuous zoom-and-pan functions.
	var panStepDistance = Math.round(parseFloat(Z.Utils.getResource('DEFAULT_PANSTEPDISTANCE')) * Z.panSpeed);
	var panX = 0, panY = 0,  smoothPanLastDeltaX = 0, smoothPanLastDeltaY = 0;
	var smoothPanGliding = null, smoothPanGlideX = null, smoothPanGlideY = null;
	var smoothPanInterval = null, smoothPanStartPt = null, smoothPanDisplayStartPt = null, smoothPanMousePt = null;
	var zoomStepDistance = (parseFloat(Z.Utils.getResource('DEFAULT_ZOOMSTEPDISTANCE')) * Z.zoomSpeed);
	if (Z.mobileDevice) { zoomStepDistance /= 2; }
	var zoomVal = 0, zapTimer = null, zapStepCount = 0;
	var zapStepDuration = parseInt(Z.Utils.getResource('DEFAULT_ZAPSTEPDURATION'), 10);
	var zapTierCurrentZoomUnscaledX, zapTierCurrentZoomUnscaledY;
	var fadeInStep = (parseFloat(Z.Utils.getResource('DEFAULT_FADEINSTEP')) * Z.fadeInSpeed);
	var fadeInInterval = null;

	// Declare viewport variables for zoom-and-pan-to-view functions.
	var zaptvDuration = parseFloat(Z.Utils.getResource('DEFAULT_ZAPTVDURATION'));
	var zaptvSteps = parseFloat(Z.Utils.getResource('DEFAULT_ZAPTVSTEPS'));
	if (Z.mobileDevice) { zaptvSteps /= 2; }
	var zaptvTimer = null, zaptvStepCurrent = 0;

	// Declare viewport variables for full view mode if needed.
	if (!Z.fullScreenVisible && !Z.fullPageVisible) {
		var fvBodW, fvBodH, fvBodO, fvDocO, fvContBC, fvContPos, fvContIdx;
		var buttonFullViewExitExternal, buttonFullViewExitExternalVisible;
	}
	
	// Set initial dimensions and location of all viewport displays.
	setSizeAndPosition(viewW, viewH, viewL, viewT);

	// Load image properties to get image width and height and tile size.  Alert user that local viewing is not
	// supported in certain browsers nor from storage alternatives other than image folders. Image properties
	// are HTML parameters from web page, bytes from image server, ZIF, PFF file, or XML values.
	if (Z.imagePath !== null && Z.imagePath != 'null') {
	
		// Prevent initialization if attempting to view ZIF or PFF file locally.
		if (Z.localUse == true && Z.tileSource == 'ZoomifyImageFile') { 
			Z.Utils.showMessage(Z.Utils.getResource('ERROR_UNSUPPORTEDLOCALVIEWING-FORMAT-ZIF'), true);
			return;
		}
		
		// Warn user if attempting to view Zoomify Image Folder locally in non-supporting browser.
		if (Z.localUse == true && (Z.browser == Z.browsers.CHROME  || Z.browser == Z.browsers.OPERA || (Z.browser == Z.browsers.IE && Z.browserVersion == 11) || (Z.browser == Z.browsers.SAFARI && Z.browserVersion >= 7))) {
			Z.Utils.showMessage(Z.Utils.getResource('ERROR_UNSUPPORTEDLOCALVIEWING-BROWSER'), true);
		}
		
		// Load byte range from ZIF or PFF or ImageProperties.xml file from Zoomify Image folder.
		var netConnector = new Z.NetConnector();
		loadImageProperties(imagePath, netConnector, viewportID);
	}

	// Initialization on callback after XML load.
	function initializeViewport (iW, iH, tW, tH, iTileCount, iVersion, iHeaderSize, iHeaderSizeTotal, iMagnification, iFocal, iQuality) {
		// Set viewport variables to XML or header values.
		Z.imageW = iW;
		Z.imageH = iH;
		Z.imageCenterX = Z.imageW / 2;
		Z.imageCenterY = Z.imageH / 2;
		IMAGE_VERSION = iVersion;
		HEADER_SIZE = iHeaderSize;
		HEADER_SIZE_TOTAL = iHeaderSizeTotal;
		TILE_COUNT = iTileCount;
		TILE_WIDTH = tW;
		TILE_HEIGHT = tH;

		// Example image server implementation: from example HTML or XML parameters.
		if (iMagnification !== null && iFocal !== null && iQuality !== null) {
			Z.sourceMagnification = iMagnification;
			Z.focal = iFocal;
			Z.quality = iQuality;
		}

		// Record tier dimensions and tile counts for fast access and ensure zoom and pan
		// initial values and limits do not conflict.
		calculateTierValues();
		self.validateXYZDefaults();

		// Set default scale for oversize backfill canvas or remove it if image size doesn't require it.
		if (tierCount > backfillTreshold3) {
			tierBackfillOversizeScale = convertZoomToTierScale(tierBackfillOversize, Z.initialZ);
			if (oD) { oCtx.scale(tierBackfillOversizeScale, tierBackfillOversizeScale); }
		} else {
			oD = oS = oCtx = null;
		}
		
		// Set default scales for other canvases.
		tierBackfillScale = convertZoomToTierScale(tierBackfill, Z.initialZ);
		tierScale = convertZoomToTierScale(tierCurrent, Z.initialZ);
		tierScalePrior = tierScale;
		if (Z.useCanvas) { vCtx.scale(tierScale, tierScale); }

		// Load backfill tiles, and set initial view.
		precacheBackfillTiles();	
		view(Z.initialX, Z.initialY, Z.initialZ, Z.initialR, null, true);
		
		// Set initial display to full screen if parameter true.
		if (Z.initialFullPage) { self.toggleFullViewMode(true); }
	
		// Enable event handlers specific to Viewport and set viewport as initialized.
		initializeViewportEventListeners();
		setInitialized(true);
		self.syncViewportRelated();
	}
	
	function clearAll (clearTileVals, clearTierVals, clearDisplayVals, clearDisps) {
		if (clearTileVals) { clearTileValues(); }
		if (clearTierVals) { clearTierValues(); }
		if (clearDisplayVals) { clearDisplayValues(); }
		if (clearDisps) { clearDisplays(); }
	}
		
	function clearTileValues () {
		// Tile support.
		tilesToLoadTotal = 0;
		tilesLoadingNamesLength = 0;
		if (typeof tilesBackfillCached !== 'undefined') {Z.Utils.arrayClear(tilesBackfillCached); }
		if (typeof tilesBackfillCachedNames !== 'undefined') {Z.Utils.arrayClear(tilesBackfillCachedNames); }
		if (typeof tilesDisplayingNames !== 'undefined') { Z.Utils.arrayClear(tilesDisplayingNames); }
		if (typeof tilesLoadingNames !== 'undefined') { Z.Utils.arrayClear(tilesLoadingNames); }
		if (typeof tilesCached !== 'undefined') { Z.Utils.arrayClear(tilesCached); }
		if (typeof tilesCachedNames !== 'undefined') { Z.Utils.arrayClear(tilesCachedNames); }
		if (typeof tilesCachedInView !== 'undefined') { Z.Utils.arrayClear(tilesCachedInView); }
		if (typeof tilesCachedInViewNames !== 'undefined') { Z.Utils.arrayClear(tilesCachedInViewNames); }
		if (typeof tilesInView !== 'undefined') { Z.Utils.arrayClear(tilesInView); }	
		if (typeof tilesInViewNames !== 'undefined') { Z.Utils.arrayClear(tilesInViewNames); }	
				
		// ZIF support.
		if (typeof tilesRetry !== 'undefined') { Z.Utils.arrayClear(tilesRetry); }
		if (typeof tilesRetryNamesChunks !== 'undefined') { Z.Utils.arrayClear(tilesRetryNamesChunks); }
		if (typeof tilesRetryNames !== 'undefined') { Z.Utils.arrayClear(tilesRetryNames); }
		if (typeof tilesBackfillRetryNames !== 'undefined') { Z.Utils.arrayClear(tilesBackfillRetryNames); }
	}

	function clearTierValues () {
		tierCount = 1;	
		tierCurrent = 0;
		tierBackfill = 0;
		tierBackfillDynamic = false;
		if (typeof tierWs !== 'undefined') { Z.Utils.arrayClear(tierWs); }
		if (typeof tierHs !== 'undefined') { Z.Utils.arrayClear(tierHs); }
		if (typeof tierWInTiles !== 'undefined') { Z.Utils.arrayClear(tierWInTiles); }
		if (typeof tierHInTiles !== 'undefined') { Z.Utils.arrayClear(tierHInTiles); }
		if (typeof tierTileCounts !== 'undefined') { Z.Utils.arrayClear(tierTileCounts); }

		// ZIF support.
		if (typeof tierTileOffsetsStart !== 'undefined') { Z.Utils.arrayClear(tierTileOffsetsStart); }
		if (typeof tierTileOffsetsCount !== 'undefined') { Z.Utils.arrayClear(tierTileOffsetsCount); }
		if (typeof tierTileOffsetChunks !== 'undefined') { Z.Utils.arrayClear(tierTileOffsetChunks); }
		if (typeof tierTileOffsetLast !== 'undefined') { Z.Utils.arrayClear(tierTileOffsetLast); }
		if (typeof tierTileByteCountsStart !== 'undefined') { Z.Utils.arrayClear(tierTileByteCountsStart); }
		if (typeof tierTileByteCountsCount !== 'undefined') { Z.Utils.arrayClear(tierTileByteCountsCount); }
		if (typeof tierTileByteCountChunks !== 'undefined') { Z.Utils.arrayClear(tierTileByteCountChunks); }
		if (typeof tierTileByteCountLast !== 'undefined') { Z.Utils.arrayClear(tierTileByteCountLast); }
	}
		
	function clearDisplayValues () {
		// Unused in Express edition.
	}
	
	function clearDisplays () {
		if (oD) { Z.Utils.clearDisplay(oD); }
		if (bD) { Z.Utils.clearDisplay(bD); }
		if (vD) { Z.Utils.clearDisplay(vD); }
		if (tC) { Z.Utils.clearDisplay(tC); }
	}
	
	function createDisplays (vpID) {
		if (typeof vpID === 'undefined' || vpID === null) { vpID = 0; }
		var vpIDStr = vpID.toString();
		
		// Create non-draggable non-moving, non-resizing deep background display for oversize
		// image temporary low-resolution fill during rapid zoom or pan while backfill and frontfill
		// tiles download. Must draw tiles on-the-fly unlike other displays.
		if (Z.useCanvas) {
			if (!oD) { 
				oversizeDisplay = Z.Utils.createContainerElement('canvas', 'oversizeDisplay' + vpIDStr, 'inline-block', 'absolute', 'visible', '1px', '1px', '0px', '0px', 'none', '0px', 'transparent none', '0px', '0px', 'normal');
				Z.ViewerDisplay.appendChild(oversizeDisplay);
				oD = oversizeDisplay;
				oS = oD.style;
			}
		}
		
		// Create draggable container for backfill and viewport displays.
		// Scaling occurs in display canvases directly or in tiles if in non-canvas browser.
		// Set position 'absolute' within parent viewerDisplay container that is set 'relative'.
		if (!cD) { 
			viewportContainer = Z.Utils.createContainerElement('div', 'viewportContainer' + vpIDStr, 'inline-block', 'absolute', 'visible', '1px', '1px', '0px', '0px', 'none', '0px', 'transparent none', '0px', '0px', 'normal');
			Z.ViewerDisplay.appendChild(viewportContainer);
			cD = viewportContainer;
			cS = cD.style;
		}

		// Create background display to fill gaps between foreground tiles in viewportDisplay.
		// Note that using canvas is practical because backfill tier is low res and thus small and canvas is CSS scaled large, not internally scaled large or drawn large.
		if (!bD) { 
			viewportBackfillDisplay = Z.Utils.createContainerElement(Z.useCanvas ? 'canvas' : 'div', 'viewportBackfillDisplay' + vpIDStr, 'inline-block', 'absolute', 'visible', '1px', '1px', '0px', '0px', 'none', '0px', 'transparent none', '0px', '0px', 'normal');
			viewportContainer.appendChild(viewportBackfillDisplay);
			bD = viewportBackfillDisplay;
			bS = bD.style;
		}

		// Create canvas or div container for image tiles.
		if (!vD) { 
			viewportDisplay = Z.Utils.createContainerElement(Z.useCanvas ? 'canvas' : 'div', 'viewportDisplay' + vpIDStr, 'inline-block', 'absolute', 'visible', '1px', '1px', '0px', '0px', 'none', '0px', 'transparent none', '0px', '0px', 'normal');
			viewportContainer.appendChild(viewportDisplay);
			vD = viewportDisplay;
			vS = vD.style;
		}

		// If using canvas browser, create transition canvas for temporary display while display canvas is updated.
		// Also create temporary canvases for unifying tile sets for new views prior to applying convolution filters.
		if (Z.useCanvas) {
			if (!tC) { 
				transitionCanvas = Z.Utils.createContainerElement('canvas', 'transitionCanvas', 'none', 'absolute', 'visible', '1px', '1px', '0px', '0px', 'none', '0px', 'transparent none', '0px', '0px', 'normal');
				viewportContainer.appendChild(transitionCanvas);
				tC = transitionCanvas;
				tS = tC.style;
			}
		}
		
		// Create canvas access variables.
		if (Z.useCanvas) {
			if (oD) { oCtx = oD.getContext('2d'); }
			bCtx = bD.getContext('2d');
			vCtx = vD.getContext('2d');
			tCtx = tC.getContext('2d');
		} else {
			bD.innerHTML = '';
			vD.innerHTML = '';
		}
	}

	// DEV NOTE: dual setSizeAndPosition functions below are workaround for undefined error on load.
	this.setSizeAndPosition = function (width, height, left, top) {
		setSizeAndPosition(width, height, left, top);
	}
	
	function setSizeAndPosition (width, height, left, top) {
		// Set Viewport size and set base values or subsequent gets and sets will fail.
		if (typeof left === 'undefined' || left === null) { left = 0; }
		if (typeof top === 'undefined' || top === null) { top = 0; }

		Z.viewerW = viewW = width;
		Z.viewerH = viewH = height;

		displayW = viewW * PAN_BUFFER;
		displayH = viewH * PAN_BUFFER;
		displayCtrX = displayW / 2;
		displayCtrY = displayH / 2;		
		displayL = -((displayW - viewW) / 2) + left;
		displayR = ((displayW - viewW) / 2) + left;
		displayT = -((displayH - viewH) / 2) + top;
		displayB = ((displayH - viewH) / 2) + top;
		
		if (oD) {
			oD.width = viewW;
			oD.height = viewH;
			oS.width = viewW + 'px';
			oS.height = viewH + 'px';
			oS.left = '0px';
			oS.top = '0px';
		}

		cD.width = displayW;
		cD.height = displayH;
		cS.width = displayW + 'px';
		cS.height = displayH + 'px';

		// Set container position. Viewport display values are static as they move via the container. Backfill display changes position and size as it scales to support Navigator panning.
		cS.left =  displayL + 'px';
		cS.top =  displayT + 'px';

		// Sync viewport display size.
		vD.width = displayW;
		vD.height = displayH;
		vS.width = displayW + 'px';
		vS.height = displayH + 'px';
		
		// Set drawing origin coordinates to viewport display center.
		if (Z.useCanvas) {
			if (oD) {
				oCtx.translate(viewW / 2, viewH / 2);
				oCtx.save();
			}
			vCtx.translate(displayCtrX, displayCtrY);
			vCtx.save();
		}
		
		// No setSizeAndPosition steps required here for non-canvas browsers because positioning
		// occurs in drawTileInHTML function based on x and y values passed in by displayTile.
	}
	
	// DEV NOTE: dual sizeAndPositionMultiple functions below are workaround for undefined error on load.
	this.setSizeAndPositionMultiple = function (width, height, left, top) {
		setSizeAndPositionMultiple(width, height, left, top);
	}
	
	this.loadImageProperties = function (imgPath, netCnnctr, vpID) {
			loadImageProperties(imgPath, netCnnctr, vpID);
	};

	function loadImageProperties (imgPath, netCnnctr, vpID) {
		// Load image properties from Zoomify Image ZIF file header, folder XML file, PFF file header, or other specified tile source.
		if (Z.tileSource == 'ZoomifyImageFile') {
			loadImagePropertiesFromZIF(imgPath, netCnnctr, vpID);
		} else if (Z.tileSource == 'ZoomifyImageFolder') {
			var imageXMLPath = Z.Utils.cacheProofPath(imgPath + '/' + 'ImageProperties.xml');
			netCnnctr.loadXML(imageXMLPath, vpID);
		}
	}

	function loadImagePropertiesFromZIF (imgPath, netCnnctr, vpID) {
		// Define constants. Load enough bytes for TIF IFDs for pyramid between 2,164,260,864 x 2,164,260,864 pixels
		// and 4,294,967,296 x 4,294,967,296 pixels (assuming a tile size of 256 x 256).
		var HEADER_START_BYTE = parseFloat(Z.Utils.getResource('DEFAULT_HEADERSTARTBYTE'));
		var HEADER_END_BYTE = parseFloat(Z.Utils.getResource('DEFAULT_HEADERENDBYTEZIF'));
		netCnnctr.loadByteRange(imgPath, HEADER_START_BYTE, HEADER_END_BYTE, 'header');
	}

	this.parseZIFHeader = function (data) {		
		clearTierValues();
		
		if (data[0] == 0x49 && data[1] == 0x49 && data[2] == 0x2b && data[3] == 0x00 && data[4] == 0x08 &&  data[5] == 0x00 && data[6] == 0x00 && data[7] == 0x00 && data[8] == 0x10 && data[9] == 0x00 && data[10] == 0x00 && data[11] == 0x00 && data[12] == 0x00 && data[13] == 0x00 && data[14] == 0x00 && data[15] == 0x00) {	

			// Set start values.
			var ifdOffset = Z.Utils.longValue(data, 8); // First IFD.
			var tagCounter = Z.Utils.longValue(data, ifdOffset); // First tag.
			var ifdCounter = 1;

			// Set key variables and constants of Zoomify Image.
			var iW = null, iH = null, tW = null, tH = null, iTileCount = null, iByteCountCount = null, iImageCount = null, iVersion = null, iHeaderSize = null, iHeaderSizeTotal = null, iMagnification = null, iFocal = null, iQuality = null;
			iImageCount=1;  // One image per ZIF file in current release.
			iVersion=2.0;  // ZIF designation (PFF latest revision v1.8).
	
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
						case 322: // Tile width.
							// DEV NOTE: Assume equal across tiers and equal to tile height in current release.
							tW = Z.Utils.intValue(data, itemOffset + 12);
							break;
						case 323: // Tile height.
							// DEV NOTE: Assume equal across tiers and equal to tile width in current release.
							tH = Z.Utils.intValue(data, itemOffset + 12);
							break;
						case 324: // Tile offsets.
							// At itemOffset, get start of tile offsets for tier, or of tile itself if only one.
							var itemCount = tierTileOffsetsCount[ifdCounter - 1] = Z.Utils.longValue(data, itemOffset + 4);
							tierTileOffsetsStart[ifdCounter - 1] = Z.Utils.longValue(data, itemOffset + 12);
							iTileCount +=  itemCount;
							break;
						case 325: // Tile byte counts.
							// At itemOffset, get start of tile byte counts for tier, or byte count itself if only one, or two byte counts if two.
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

			iW = tierWs[0];
			iH = tierHs[0];
			tierCount = ifdCounter - 1;

			// Invert array orders so that 0 element is thumbnail tier not source tier.
			tierWs.reverse();
			tierHs.reverse();
			tierTileOffsetsCount.reverse();
			tierTileOffsetsStart.reverse();
			tierTileByteCountsCount.reverse();
			tierTileByteCountsStart.reverse();
			
			// Debug option: Display ZIF header values.
			/* console.log('Width & Height: ' + iW + ' & ' + iH);
			console.log('Tile Count: ' + iTileCount);
			console.log('tierWs: ' + tierWs.toString());
			console.log('tierTileOffsetsCount: ' + tierTileOffsetsCount.toString());
			console.log('tierTileOffsetsStart: ' + tierTileOffsetsStart.toString());
			console.log('tierTileByteCountsCount: ' + tierTileByteCountsCount.toString());
			console.log('tierTileByteCountsStart: ' + tierTileByteCountsStart.toString());
			*/

			// Initialize or reinitialize Viewport.
			if (!isNaN(iW) && iW > 0 && !isNaN(iH) && iH > 0 && !isNaN(tW) && tW > 0 && !isNaN(tH) && tH > 0 && iTileCount > 0) {
				if (!self.getInitialized()) {
					initializeViewport(iW, iH, tW, tH, iTileCount, iVersion, iHeaderSize, iHeaderSizeTotal, iMagnification, iFocal, iQuality);
				} else {
					reinitializeViewport(iW, iH, tW, tH, iTileCount, iVersion, iHeaderSize, iHeaderSizeTotal, iMagnification, iFocal, iQuality);
				}
			} else {
				if (Z.tileSource == 'ZoomifyImageFolder') {
					Z.Utils.showMessage(Z.Utils.getResource('ERROR_IMAGEPROPERTIESXMLINVALID'));
				} else {
					Z.Utils.showMessage(Z.Utils.getResource('ERROR_IMAGEPROPERTIESINVALID'));
				}
			}
		}
	}

	this.parseZIFOffsetChunk = function (data, chunkID) {
		var index = Z.Utils.arrayIndexOfObjectValue(tierTileOffsetChunks, 'chunkID', chunkID);
		if (index != -1) {
			tierTileOffsetChunks[index].chunk = data;
			selectTilesRetryZIF(chunkID, 'offset');
		}
	}

	this.parseZIFByteCountChunk = function (data, chunkID) {
		var index = Z.Utils.arrayIndexOfObjectValue(tierTileByteCountChunks, 'chunkID', chunkID);
		if (index != -1) {
			tierTileByteCountChunks[index].chunk = data;
			selectTilesRetryZIF(chunkID, 'byteCount');
		}
	}

	this.parseZIFImage = function (data, tile, target) {		
		var src = 'data:image/jpeg;base64,' + Z.Utils.encodeBase64(data);
		var loadHandler;
		if (target == 'image-display') {
			loadHandler = onTileLoad;
		} else if (target == 'image-backfill') {
			loadHandler = onTileBackfillLoad;
		} else if (target == 'navigator') {
			loadHandler = Z.Navigator.initializeNavigator;
		}
		var func = Z.Utils.createCallback(null, loadHandler, tile);
		Z.Utils.createImageElementFromBytes(src, func);
	}

	this.parseImageXML = function (xmlDoc) {
		parseImageXML(xmlDoc);
	}

	function parseImageXML (xmlDoc, callback) {		
		clearTierValues();
		
		if (typeof self.getInitialized === 'undefined') {
			var viewportInitTimer = window.setTimeout( function () { parseImageXML(xmlDoc, callback); }, 100);
		} else {
			// Get key properties of Zoomify Image and initialize Viewport.
			var iW = null, iH = null, tW = null, tH = null, iTileCount = null, iImageCount = null, iVersion = null, iHeaderSize = null, iHeaderSizeTotal = null, iMagnification = null, iFocal = null, iQuality = null;

			if (Z.tileSource == 'ZoomifyImageFolder') {
				iW = parseInt(xmlDoc.documentElement.getAttribute('WIDTH'), 10);
				iH = parseInt(xmlDoc.documentElement.getAttribute('HEIGHT'), 10);
				iTileCount = parseInt(xmlDoc.documentElement.getAttribute('NUMTILES'), 10);
				iImageCount = parseInt(xmlDoc.documentElement.getAttribute('NUMIMAGES'), 10);
				iVersion = parseInt(xmlDoc.documentElement.getAttribute('VERSION'), 10);
				tW = tH = parseInt(xmlDoc.documentElement.getAttribute('TILESIZE'), 10);
			}

			// DEV NOTE: optional HTML parameter custom tile dimensions override defaults, XML values, or server provided values.
			if (Z.tileW !== null) { tW = Z.tileW; }
			if (Z.tileH !== null) { tH = Z.tileH; }

			// Allow for minimal cross-domain XML and incorrectly edited image folder XML.
			if (Z.tileSource == 'ZoomifyImageFolder' || Z.tileSource == 'ImageServer') {
				if (tW === null || isNaN(tW)) { tW = TILE_WIDTH; }
				if (tH === null || isNaN(tH)) { tH = TILE_HEIGHT; }
				if (iTileCount === null || isNaN(iTileCount)) { iTileCount = 1; }
			}

			if (!isNaN(iW) && iW > 0 && !isNaN(iH) && iH > 0 && !isNaN(tW) && tW > 0 && !isNaN(tH) && tH > 0 && iTileCount > 0) {
				initializeViewport(iW, iH, tW, tH, iTileCount, iVersion, iHeaderSize, iHeaderSizeTotal, iMagnification, iFocal, iQuality, callback);
			} else {
				if (Z.tileSource == 'ZoomifyImageFolder') {
					Z.Utils.showMessage(Z.Utils.getResource('ERROR_IMAGEPROPERTIESXMLINVALID'));
				} else {
					Z.Utils.showMessage(Z.Utils.getResource('ERROR_IMAGEPROPERTIESINVALID'));
				}
			}
		}
	}

	function calculateTierValues () {
		var tilesCounted;
		if (Z.tileSource == 'ZoomifyImageFile') {
			tilesCounted = calculateTierValuesZIFMethod();
		} else {
			tilesCounted = calculateTierValuesSecondMethod();
			if (tilesCounted != TILE_COUNT && (Z.tileSource == 'ZoomifyImageFolder' || Z.tileSource == 'ZoomifyImageFile' || Z.tileSource == 'ZoomifyPFFFile')) {
				tilesCounted = calculateTierValuesFirstMethod();
				if (tilesCounted != TILE_COUNT) {
					Z.Utils.showMessage(Z.Utils.getResource('ERROR_IMAGETILECOUNTINVALID'));
				}
			}
		}
	}

	function calculateTierValuesZIFMethod () {		
		// ZIF files contain tier width, height, and tile counts.  Values extracted
		// in function parseZIFHeader.  Minimal additional values derived here.
		for (var t = tierCount - 1; t >= 0; t--) {
			tierWInTiles[t] = Math.ceil(tierWs[t] / TILE_WIDTH);
			tierHInTiles[t] = Math.ceil(tierHs[t] / TILE_HEIGHT);
			tierTileCounts[t] = tierWInTiles[t] * tierHInTiles[t];
		}
	}

	function calculateTierValuesSecondMethod () {
		// Determine the number of tiers.
		var tempW = Z.imageW;
		var tempH = Z.imageH;
		while (tempW > TILE_WIDTH || tempH > TILE_HEIGHT) {
			tempW = tempW / 2;
			tempH = tempH / 2;
			tierCount++;
		}

		// Determine and record dimensions of each image tier.
		tempW = Z.imageW;
		tempH = Z.imageH;
		var tileCounter = 0;
		for (var t = tierCount - 1; t >= 0; t--) {
			tierWs[t] = tempW;
			tierHs[t] = tempH;
			tierWInTiles[t] = Math.ceil(tierWs[t] / TILE_WIDTH);
			tierHInTiles[t] = Math.ceil(tierHs[t] / TILE_HEIGHT);
			tierTileCounts[t] = tierWInTiles[t] * tierHInTiles[t];
			tempW = tempW / 2;
			tempH = tempH / 2;

			tileCounter += tierTileCounts[t];
		}
		
		// Debug option: console.log('New method: ' + tileCounter + '  ' + TILE_COUNT);
		return tileCounter;
	}

	function calculateTierValuesFirstMethod () {
		// Clear values from prior calculation attempt.
		tierWs =  [];
		tierHs =  [];
		tierWInTiles =  [];
		tierHInTiles =  [];
		tierCount = 1;

		// Determine the number of tiers.
		var pyramidType = 'DIV2';
		var tempW = Z.imageW;
		var tempH = Z.imageH;
		var divider = 2;
		while (tempW > TILE_WIDTH || tempH > TILE_HEIGHT) {
			if (pyramidType == 'Div2') {
				tempW = Math.floor(tempW / 2);
				tempH = Math.floor(tempH / 2);
			} else if (pyramidType == 'Plus1Div2') {
				tempW = Math.floor((tempW+1) / 2);
				tempH = Math.floor((tempH+1) / 2);
			} else {
				tempW = Math.floor(Z.imageW / divider)
				tempH = Math.floor(Z.imageH / divider);
				divider *= 2;
				if (tempW % 2) { tempW++; }
				if (tempH % 2) { tempH++; }
			}
			tierCount++;
		}

		// Determine and record dimensions of each image tier.
		tempW = Z.imageW;
		tempH = Z.imageH;
		divider = 2;
		tileCounter = 0;
		for (var t = tierCount - 1; t >= 0; t--) {
			tierWInTiles[t] = Math.floor(tempW / TILE_WIDTH);
			if (tempW % TILE_WIDTH) { tierWInTiles[t]++; }
			tierHInTiles[t] = Math.floor(tempH / TILE_HEIGHT);
			if (tempH % TILE_HEIGHT) { tierHInTiles[t]++; }
			tierTileCounts[t] = tierWInTiles[t] * tierHInTiles[t];

			tileCounter += tierTileCounts[t];

			tierWs[t] = tempW;
			tierHs[t] = tempH;
			if (pyramidType == 'Div2') {
				tempW = Math.floor(tempW / 2);
				tempH = Math.floor(tempH / 2);
			} else if (pyramidType == 'Plus1Div2') {
				tempW = Math.floor((tempW + 1) / 2);
				tempH = Math.floor((tempH + 1) / 2);
			} else {
				tempW = Math.floor(Z.imageW / divider)
				tempH = Math.floor(Z.imageH / divider);
				divider *= 2;
				if (tempW % 2) { tempW++; }
				if (tempH % 2) { tempH++; }
			}
		}

		// Debug option: console.log('Old method: ' + tileCounter + '  ' + TILE_COUNT);
		return tileCounter;
	}

	this.validateXYZDefaults = function (override) {
		if (override) { Z.Utils.resetParametersXYZ(Z.parameters); }

		// Get default values.
		var iX = parseFloat(Z.Utils.getResource('DEFAULT_INITIALX'));
		var iY = parseFloat(Z.Utils.getResource('DEFAULT_INITIALY'));
		var iZ = parseFloat(Z.Utils.getResource('DEFAULT_INITIALZOOM'));
		var iR = parseFloat(Z.Utils.getResource('DEFAULT_INITIALR'));
		var mnZ = parseFloat(Z.Utils.getResource('DEFAULT_MINZOOM'));
		var mxZ = parseFloat(Z.Utils.getResource('DEFAULT_MAXZOOM'));
		var niX = !isNaN(iX) ? iX : null;
		var niY = !isNaN(iY) ? iY : null;
		var niZ = !isNaN(iZ) ? iZ : null;
		var niR = !isNaN(iR) ? iR : null;
		var nmnZ = !isNaN(mnZ) ? mnZ : null;
		var nmxZ = !isNaN(mxZ) ? mxZ : null;

		// Set default values for all or only specific variables, where parameters are not set.
		if (!Z.parameters) {
			Z.initialX = niX;
			Z.initialY = niY;
			Z.initialZ = niZ;
			Z.initialR = niR;
			Z.minZ = nmnZ;
			Z.maxZ = nmxZ;
		} else {
			if (!Z.parameters.zInitialX) {  Z.initialX = niX; }
			if (!Z.parameters.zInitialY) {  Z.initialY = niY; }
			if (!Z.parameters.zInitialZoom) {  Z.initialZ = niZ; }
			if (!Z.parameters.zInitialRotation) {  Z.initialR = niR; }
			if (!Z.parameters.zMinZoom) {  Z.minZ = nmnZ; }
			if (!Z.parameters.zMaxZoom) {  Z.maxZ = nmxZ; }
		}

		// Set pan center point as default if required.
		if (Z.initialX === null) { Z.initialX = Z.imageW / 2; }
		if (Z.initialY === null) { Z.initialY = Z.imageH / 2; }

		// Set defaults if required.
		Z.fitZ = self.calculateZoomToFit(0);
		var currentR = (self.getInitialized()) ? self.getRotation() : Z.initialR;
		Z.fitR = self.calculateZoomToFit(currentR);
		if (Z.initialZ === null || Z.initialZ == -1) { Z.initialZ = Z.fitR; }
		if (Z.minZ === null || Z.minZ == -1) { Z.minZ = Z.fitZ; }
		if (Z.maxZ === null || Z.maxZ == -1) { Z.maxZ = Z.fitZ; }

		// Constrain initial zoom within min and max zoom.
		if (Z.initialZ < Z.minZ) { Z.initialZ = Z.minZ; }
		if (Z.initialZ > Z.maxZ) { Z.initialZ = Z.maxZ; }
	}



	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
	//:::::::::::::::::::::::::::::::::: GET & SET FUNCTIONS :::::::::::::::::::::::::::::::::
	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::

	this.getInitialized = function () {
		return getInitialized();
	}

	function getInitialized () {
		return isInitialized;
	}

	function setInitialized (initialized) {
		isInitialized = initialized;
		if (initialized) {
			Z.Utils.validateCallback('viewportInitialized');
			if (Z.Viewport && Z.Viewport.getInitialized() && Z.Toolbar && Z.Toolbar.getInitialized() && Z.Navigator && Z.Navigator.getInitialized()) {
				Z.Utils.validateCallback('viewerInitialized');
			}
		}
	}
	
	this.getParsingXML = function () {
		return parsingXML;
	}
	
	this.getAnnotationsLoaded = function () {
		return annotationsLoaded;
	}

	this.getW = function () {
		return displayW;
	}

	this.getImagePath = function () {
		return imagePath;
	}
	
	this.setImagePath = function (value) {
		imagePath = value;
	}
	
	this.getViewportID = function () {
		return viewportID;
	}

	this.getH = function () {
		return displayH;
	}

	this.getTierCount = function () {
		return tierCount;
	}

	this.getTileW = function () {
		return TILE_WIDTH;
	}

	this.getTileH = function () {
		return TILE_HEIGHT;
	}

	this.getTierCurrent = function () {
		return tierCurrent;
	}

	this.getTierBackfill = function () {
		return tierBackfill;
	}

	this.getTierBackfillDynamic = function () {
		return tierBackfillDynamic;
	}

	this.getTierBackfillOversize = function () {
		return tierBackfillOversize;
	}
	
	this.getTierScale = function () {
		return tierScale;
	}

	this.getX = function () {
		var deltaX = parseFloat(cS.left) - displayL;
		var currentZ = self.getZoom();
		var currentX = Z.imageX - (deltaX / currentZ);
		return currentX;
	}

	this.getY = function () {
		var deltaY = parseFloat(cS.top) - displayT;
		var currentZ = self.getZoom();
		var currentY = Z.imageY - (deltaY / currentZ);
		return currentY;
	}

	this.getZoom = function () {
		var currentZ = convertTierScaleToZoom(tierCurrent, tierScale);
		return currentZ;
	}

	this.getRotation = function () {
		// DEV NOTE: returning current rather than stored value by processing of CSS tranform matrix is in development.
		return Z.imageR;
	}

	this.getTiersScaleUpMax = function () {
		return TIERS_SCALE_UP_MAX;
	}

	this.getTiersScaleDownMax = function () {
		return TIERS_SCALE_DOWN_MAX;
	}

	this.getTilesCacheMax = function () {
		return TILES_CACHE_MAX;
	}

	this.getTierWs = function () {
		return tierWs.join(',');
	}

	this.getTierHs = function () {
		return tierHs.join(', ');
	}

	this.getTierTileCounts = function () {
		return tierTileCounts.join(', ');
	}

	this.getTilesLoadingNames = function () {
		var tilesLoading = (tilesLoadingNames.join(', ') == '') ? 'Current view loading complete' : tilesLoadingNames.join(', ');
		return tilesLoading;
	}

	this.getConstrainPan = function (value) {
		return Z.constrainPan;
	}

	this.setConstrainPan = function (value) {
		if (value == 0) { 
			Z.constrainPan = false;
		}
		Z.constrainPanStrict = (value == 2) ? true : false;
		if (Z.constrainPan && Z.constrainPanStrict) {
			self.toggleConstrainPan(true);
		}
	}
			
	this.getSmoothPan = function () {
		return Z.smoothPan;
	}

	this.setSmoothPan = function (value) {
		Z.smoothPan = value;
	}
			
	this.getSmoothPanEasing = function () {
		return Z.smoothPanEasing;
	}

	this.setSmoothPanEasing = function (value) {
		Z.smoothPanEasing = value;
	}
			
	this.getSmoothPanGlide = function () {
		return Z.smoothPanGlide;
	}

	this.setSmoothPanGlide = function (value) {
		Z.smoothPanGlide = value;
	}

	this.setVisibility = function (visible) {
		visibility(visible);
	}
	
	function visibility (visible) {
		var dispValue = (visible) ? 'inline-block' : 'none';
		if (oversizeDisplay && !oS) { oS = oversizeDisplay.style; }
		if (oS) { oS.display = dispValue; }
		if (viewportContainer && !cS) { cS = viewportContainer.style; }
		if (cS) { cS.display = dispValue; }
	}
	
	

	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
	//:::::::::::::::::::::::::::::::: CORE FUNCTIONS :::::::::::::::::::::::::::::::
	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::

	function precacheBackfillTiles () {
		precacheBackfillTileNames(backfillChoice0);
		backfillTresholdCached0 = true;
		if (tierCount > backfillTreshold1) {
			precacheBackfillTileNames(backfillChoice1);
			backfillTresholdCached1 = true;
			if (tierCount > backfillTreshold2) {
				precacheBackfillTileNames(backfillChoice2);
				backfillTresholdCached2 = true;
			}
		}
		tilesBackfillCachedNames.sort();				
		tilesBackfillCachedNames = Z.Utils.arrayUnique(tilesBackfillCachedNames);
		loadNewTiles(tilesBackfillCachedNames, onTileBackfillLoad, 'simple', 'image-backfill');
	}

	function precacheBackfillTileNames (tier) {
		var backfillColumnR = tierWInTiles[tier] - 1;
		var backfillRowB = tierHInTiles[tier] - 1;
		for (var columnCntr = 0; columnCntr <= backfillColumnR; columnCntr++) {
			for (var rowCntr = 0; rowCntr <= backfillRowB; rowCntr++) {
				tilesBackfillCachedNames[tilesBackfillCachedNames.length] = tier + '-' + columnCntr + '-' + rowCntr;
			}
		}
	}

	function updateViewWhilePanning (stepX, stepY) {
		// Streamlined version of updateView code (which is called in full form on pan end).
		// DEV NOTE: Updating tiles while panning disabled. Requires optimization.
	}

	// Main drawing function called after every change of view.  First reposition and rescale backfill, viewport and related 
	// displays to transfer any panning and/or scaling from container and CSS values to canvas or tile image values.
	this.updateView = function (override) {
		// First ensure any action is needed.
		if ((typeof override !== 'undefined' && override === true) || tierScale != tierScalePrior || self.getZoom() != Z.imageZ || parseFloat(cS.left) != displayL || parseFloat(cS.top) != displayT) {
			var changeBuffer = 1; // Update current viewport backfill.
			if(!Z.slideStack || (vpID > Z.viewportCurrentID - changeBuffer && vpID < Z.viewportCurrentID + changeBuffer)) {

				// Record values for callback validation at completion of function.
				var viewPanned = false, viewZoomed = false;
				if (parseFloat(cS.left) != displayL || parseFloat(cS.top) != displayT) { viewPanned = true; }
				if (tierScale != tierScalePrior || Z.imageZ != Z.priorZ) { viewZoomed = true; }

				// If no rotation prior values not yet set in reset function so set here.
				recordPriorViewCoordinates();

				// Recenter position of container of displays and reset any scaling of canvases or
				// tile image elements. This prepares all objects for new content.
				resetDisplays(override);

				// If zooming, change viewport and backfill tiers if necessary.
				var delayClear = false;
				if ((typeof override !== 'undefined' && override) || tierScale != tierScalePrior || self.getZoom() != Z.imageZ || !isInitialized) {
					selectTier();
					selectBackfillTier();
					redisplayCachedTiles(bD, tierBackfill, tilesBackfillCached, 'simple', false, '2. Updating view: changing tier - backfill');
					if (!override && TILES_CACHE_MAX > 0) { delayClear = true; }
				} else {
					self.validateView('updateView-noChange');
				}

				// If zooming or panning, refill viewport with cached tiles or load new tiles. However, if no new tiles needed and convolution filter applied then tiles 
				// have been drawn to temp canvas from cache and must now be filtered as one data object and then drawn to viewport display canvas.
				if (tierBackfillDynamic) { 
					selectTiles(true);
				} else {
					if (oD) { Z.Utils.clearDisplay(oD); }
				}
			}
			
			// Update current viewport frontfill only. 
			selectTiles();				
			redisplayCachedTiles(vD, tierCurrent, null, 'centerOut', delayClear, '3. Updating view: prior to loading of any new tiles');

			if (tilesLoadingNames.length > 0) {
				loadNewTiles(tilesLoadingNames, onTileLoad, 'centerOut', 'image-display');
			}

			// Update related displays and components.
			self.syncViewportRelated();
			 
			// Validate all view change callbacks.
			if (viewPanned) { Z.Utils.validateCallback('viewPanned'); }
			if (viewZoomed) { Z.Utils.validateCallback('viewZoomed'); }
			if (viewPanned || viewZoomed) { Z.Utils.validateCallback('viewChanged'); }
		}
	}

	function resetDisplays (override) {
		// If display scaled or panned, reset scale and position to maintain container center
		// point and adjust current tiles to offset change and fill view while new tiles load.
		var redisplayRequired = false;

		// Test for scaling to reset.
		if (override || parseFloat(vS.width) != vD.width) {

			if (Z.useCanvas) {
				// Reset viewport display by returning to start values and reset viewport canvas then transfer CSS scaling to internal canvas scale.
				vS.width = vD.width + 'px';
				vS.height = vD.height + 'px';
				vS.left = '0px';
				vS.top = '0px';
				vCtx.restore();
				vCtx.save();
				vCtx.scale(tierScale, tierScale);
				
				// Backfill display resized and rescaled depending on whether display is dynamic and partially filled or static and complete as determined in function selectBackfillTier.
				// Backfill positioning and offsetting occurs below. Scaling occurs in the scaleTierToZoom or redisplayCachedTiles functions depending on whether backfill display is 
				// implemented as a canvas or HTML div. Oversize backfill display, if present, is always implemented as a canvas as redraw must be fast to provide benefit. 
				if (bD) { 
					if (tierBackfillDynamic) {
						// Reset backfill display by returning to start values and reset backfill canvas then transfer CSS scaling to internal canvas scale.
						bS.width = bD.width + 'px';
						bS.height = bD.height + 'px';
						bS.left = backfillL + 'px';
						bS.top = backfillT + 'px';
						bCtx.restore();
						bCtx.save();
						bCtx.scale(tierBackfillScale, tierBackfillScale);
					} else {	
						bS.width = backfillW + 'px';
						bS.height = backfillH + 'px';
						bS.left = backfillL + 'px';
						bS.top = backfillT + 'px';		
					}
				}

			}
			// No 'else' clause here for non-canvas browsers because scaling occurs in the
			// drawTileInHTML function based on tierScale passed in by displayTile. The
			// dimensions of the displays are unimportant as the tiles are drawn to overflow.
			// The positions of the displays are set below where panning changes are reset.

			redisplayRequired = true;
		}

		// Test for panning to reset.  Update imageX and imageY to offset so that
    		// when tiles are redrawn they will be in the same position in the view.
    		if (override || parseFloat(cS.left) != displayL || parseFloat(cS.top) != displayT) {

    			// Calculate pan change in position.
			var deltaX = parseFloat(cS.left) - displayL;
    			var deltaY = parseFloat(cS.top) - displayT;

			// Correct coordinates for mouse-panning.
			if (Z.imageR != 0) {
				var deltaPt = Z.Utils.rotatePoint(deltaX, deltaY, Z.imageR);
				deltaX = deltaPt.x;
				deltaY = deltaPt.y;
			}

    			// Recenter viewport display.
			cS.left = displayL + 'px';
			cS.top = displayT + 'px';

			// Reset backfill tracking variables and reposition backfill display to offset container recentering. Backfill will not 
			// be redrawn in the redisplayRequired clause below. If tierBackfillDynamic, full reset occurs in function selectBackfillTier.
			if (!tierBackfillDynamic) {
				backfillL = (parseFloat(bS.left) + deltaX);
				backfillT = (parseFloat(bS.top) + deltaY);
				bS.left = backfillL + 'px';
				bS.top = backfillT + 'px';
			}
			
			// Update imageX and imageY values to offset.
			var currentZ = self.getZoom();
			Z.imageX = Z.imageX - (deltaX / currentZ);
    			Z.imageY = Z.imageY - (deltaY / currentZ);

			redisplayRequired = true;
		}

		if (redisplayRequired) {
			redisplayCachedTiles(vD, tierCurrent, tilesCached, 'centerOut', false, '1a. Updating view: resetting display positions');
			if (tierBackfillDynamic) { redisplayCachedTiles(bD, tierBackfill, tilesBackfillCached, 'simple', false, '1b. Updating view: resetting backfill positions'); }
		}
    	}

	function selectTier () {
		// If tier has been scaled translate scaling to zoom tracking variable.
		if (tierScale != tierScalePrior) { Z.imageZ = self.getZoom(); }
		if (Z.imageZ < Z.minZ) { Z.imageZ = Z.minZ; } // Prevent infinite loop on constraint failure in case of JS timing errors.

		// Determine best image tier and scale combination for intended zoom.
		var calcZ = TIERS_SCALE_UP_MAX;
		var tierTarget = tierCount;
		while(calcZ / 2 >= Z.imageZ) {
			tierTarget--;
			calcZ /= 2;
		}
		tierTarget = (tierTarget - 1 < 0) ? 0 : tierTarget - 1; // Convert to array base 0.
		var tierScaleTarget = convertZoomToTierScale(tierTarget, Z.imageZ);

		// If zooming, apply new tier and scale calculations.  No steps required here for the
		// drawing canvas as its scale does not change, only the control point coordinates do.
		if (tierTarget != tierCurrent || tierScaleTarget != tierScale) {
			if (Z.useCanvas) {
				vCtx.restore();
				vCtx.save();
				vCtx.scale(tierScaleTarget, tierScaleTarget);
			}
			// No steps required here for non-canvas browsers because scaling occurs
			// in drawTileInHTML function based on tierScale passed in by displayTile.

			// Reset tier and zoom variables.
			if (tierCurrent != tierTarget) { tierChanged = true; }
			tierCurrent = tierTarget;
			tierScale = tierScaleTarget;
		}
		tierScalePrior = tierScale;
	}

	function selectBackfillTier () {
		// Use high backfill tier behind high frontfill tiers to avoid blurry backfill when panning at full zoom. Use 0 backfill tier 
		// behind low frontfill tiers to avoid tiles gaps lining up. Backfill tiles for tiers 0 to 3 are precached (depending on total 
		// image tiers) in precacheBackfillTiles in initializeViewport or reinitializeViewport and then loaded in redisplayCachedTiles
		// in updateView. Deep zoom on large images will force dynamic loading and positioning of backfill tiles.
		tierBackfillDynamic = false;
		if (tierCurrent > backfillTreshold3) {
			tierBackfill = tierCurrent - backfillDynamicAdjust;
			tierBackfillDynamic = true;
		} else {
			tierBackfill = (tierCurrent > backfillTreshold2) ? backfillChoice2 : (tierCurrent > backfillTreshold1) ? backfillChoice1 : backfillChoice0;
		}
		
		tierBackfillScale = convertZoomToTierScale(tierBackfill, Z.imageZ);
		tierBackfillScalePrior = tierBackfillScale;
		
		var tierBackfillW = tierWs[tierBackfill];
		var tierBackfillH = tierHs[tierBackfill];	

		// Convert current pan position from image values to tier values.
		var deltaX = Z.imageX * Z.imageZ;
		var deltaY = Z.imageY * Z.imageZ;
		
		// Set backfill globals for use during fast scaling then set backfill display dimensions and position. If backfill is dynamic, no steps 
		// required for non-canvas browsers because scaling occurs in drawTileInHTML function based on tierScale passed in by displayTile.
		if (tierBackfillDynamic) {
			var buffer = BACKFILL_BUFFER;
			backfillW = displayW * buffer;
			backfillH = displayH * buffer;
			backfillL = -(displayW / buffer);
			backfillT = -(displayH / buffer);
			backfillCtrX = displayCtrX * buffer;
			backfillCtrY = displayCtrY * buffer;
			bD.width = backfillW;
			bD.height = backfillH;		
			bS.width = bD.width + 'px';
			bS.height = bD.height + 'px';
			bS.left = backfillL + 'px';
			bS.top = backfillT + 'px';
			if (Z.useCanvas) {
				if (oD) {
					tierBackfillOversizeScale = convertZoomToTierScale(tierBackfillOversize, Z.imageZ);
					oCtx.restore();
					oCtx.save();
					oCtx.scale(tierBackfillOversizeScale, tierBackfillOversizeScale);
					if (Z.imageR != 0) {
						oCtx.rotate(Z.imageR * Math.PI / 180);
					}
				}
				bCtx.restore();
				bCtx.translate(backfillCtrX, backfillCtrY);
				bCtx.save();
				bCtx.scale(tierBackfillScale, tierBackfillScale);
			}
			
		} else {
			// Set backfill globals for use during fast scaling then set backfill display dimensions and position.
			backfillW = tierBackfillW * tierBackfillScale;
			backfillH = tierBackfillH * tierBackfillScale;
			backfillL = (displayCtrX - deltaX);
			backfillT = (displayCtrY - deltaY);
			bD.width = tierBackfillW;
			bD.height = tierBackfillH;
			if (Z.useCanvas) {
				bS.width = backfillW + 'px';
				bS.height = backfillH + 'px';
			}			
			bS.left = backfillL + 'px';
			bS.top = backfillT + 'px';
		}
	}

	// Calculate tiles at edges of viewport for current view then store names of tiles in view. Identify 
	// required tiles that have not been previously loaded. Identify tiles needed for current view that 
	// have been previously loaded. Remove previously loaded tile names to allow redisplay rather 
	// than reload. Update loading tracking variable and also progress display if enabled. Remove 
	// and re-add previously loaded tile names to promote so as to avoid clearing on cache validation. 
	// Clear collection of tiles in current view before it is refilled in onTileLoad function. First ensure 
	// all tiles' alpha values are set to 1 for drawing in progress and future use from cache. Implement 
	// for backfill only if backfill is partially filled rather than completely precached due to the size of 
	// the total image and the degree of current zoom. 
	function selectTiles (backfill) {	
		if (!backfill) {				
			// Clear tracking lists.
			Z.Utils.arrayClear(tilesDisplayingNames);
			Z.Utils.arrayClear(tilesCachedInView);
			Z.Utils.arrayClear(tilesCachedInViewNames);
			Z.Utils.arrayClear(tilesLoadingNames);
			
			// Determine edge tiles of view.
			var bBox = self.getViewportDisplayBoundingBoxInTiles();
			
			// Determine tiles in view.
			for (var columnCntr = bBox.l, tR = bBox.r; columnCntr <= tR; columnCntr++) {
				for (var rowCntr = bBox.t, tB = bBox.b; rowCntr <= tB; rowCntr++) {
					var tileName = tierCurrent + '-' + columnCntr + '-' + rowCntr;
					tilesDisplayingNames[tilesDisplayingNames.length] = tileName;
					tilesLoadingNames[tilesLoadingNames.length] = tileName;
				}
			}
			
			// If current tier matches a precached backfill tier determine cached backfill tiles useful for frontfill and remove from loading list. Backfill tiles also in frontfill will be used in function onTileLoad called by onTileBackfillLoad.
			if (self.getInitialized() && tilesBackfillCached.length > 0 && (tierCurrent == backfillChoice0 || tierCurrent == backfillChoice1 || tierCurrent == backfillChoice2)) {
				for (var i = 0, j = tilesBackfillCached.length; i < j; i++) {
					var tile = tilesBackfillCached[i];
					if (tile && tile.t == tierCurrent && tile.c >= bBox.l && tile.c <= bBox.r && tile.r >= bBox.t && tile.r <= bBox.b) {
						tilesCachedInViewNames[tilesCachedInViewNames.length] = tile.name;					
						tilesCachedInView[tilesCachedInView.length] = tile;
						var index = Z.Utils.arrayIndexOf(tilesLoadingNames, tile.name);
						if (index != -1) { tilesLoadingNames = Z.Utils.arraySplice(tilesLoadingNames, index, 1); }
					}
				}
			}
			
			// Determine cached frontfill tiles in view and remove from loading list. Backfill tiles also in frontfill will be used in function onTileLoad called by onTileBackfillLoad.
			for (var i = 0, j = tilesCached.length; i < j; i++) {
				var tile = tilesCached[i];
				if (tile && tile.t == tierCurrent && tile.c >= bBox.l && tile.c <= bBox.r && tile.r >= bBox.t && tile.r <= bBox.b) {
					var index = Z.Utils.arrayIndexOf(tilesCachedInViewNames, tile.name);
					if (index == -1) {
						tilesCachedInViewNames[tilesCachedInViewNames.length] = tile.name;					
						tilesCachedInView[tilesCachedInView.length] = tile;
					}
					var index2 = Z.Utils.arrayIndexOf(tilesLoadingNames, tile.name);
					if (index2 != -1) { tilesLoadingNames = Z.Utils.arraySplice(tilesLoadingNames, index2, 1); }
				}
			}
			
			// Fully fade-in cached tiles in view and clear lists.
			if (tilesLoadingNamesLength != 0) {
				for (var i = 0, j = tilesInView.length; i < j; i++) {
					var tile = tilesInView[i];
					tile.alpha = 1;
				}
				Z.Utils.arrayClear(tilesInView);
				Z.Utils.arrayClear(tilesInViewNames);
			}
			
			// Debug modes differ in validation and values displayed. Passing array lengths for validation and array 
			// values for display. Redundancy allows non-debug validation without passing entire array contents.
			if (Z.debug == 0 || Z.debug == 1) {
				self.validateView('tilesToDisplay', null, tilesDisplayingNames.length);
				self.validateView('tilesInCache', null, tilesCachedInViewNames.length);
				self.validateView('tilesToLoad', null, tilesLoadingNames.length);
			} else if (Z.debug == 2 || Z.debug == 3) {
				self.validateView('tilesToDisplay', null, tilesDisplayingNames.length, tilesDisplayingNames);
				self.validateView('tilesInCache', null, tilesCachedInViewNames.length, tilesCachedInViewNames);
				self.validateView('tilesToLoad', null, tilesLoadingNames.length, tilesLoadingNames);
			}
			
		} else {
			var bBox = self.getViewportDisplayBoundingBoxInTiles(tierBackfill);
			Z.Utils.arrayClear(tilesBackfillCachedNames);
			for (var columnCntr = bBox.l, tR = bBox.r; columnCntr <= tR; columnCntr++) {
				for (var rowCntr = bBox.t, tB = bBox.b; rowCntr <= tB; rowCntr++) {
					tilesBackfillCachedNames[tilesBackfillCachedNames.length] = tierBackfill + '-' + columnCntr + '-' + rowCntr;
				}
			}
			
			self.validateView('tilesToLoad-backfill', null, null, tilesBackfillCachedNames);
			loadNewTiles(tilesBackfillCachedNames, onTileBackfillLoad, 'simple', 'image-backfill');
		}
	}
	
	function redisplayCachedTiles (display, tier, cacheArray, drawMethod, delayClear, purpose) {
		// If using canvas browser, display content of temporary transition canvas while display canvas
		// is updated. In non-canvas browsers, draw directly to display, optionally using
		// center-out order. Clear tiles previously drawn or wait until all tiles load - per parameter.
		if (!delayClear) { Z.Utils.clearDisplay(display); }
		
		if (drawMethod == 'canvasCopy') {
			Z.Utils.clearDisplay(vD);
			vCtx.restore();
			vCtx.save();
			vCtx.scale(1, 1);
			vCtx.drawImage(tC, -displayCtrX, -displayCtrY);
			vCtx.restore();
			vCtx.save();
			vCtx.scale(tierScale, tierScale);
			
		} else {
			// Calculate tiles at edges of viewport display for current view.
			var bBox = self.getViewportDisplayBoundingBoxInTiles(tier);
			var cacheArrayInView = [];
			
			// Determine cached tiles in view.
			if (cacheArray === null) {
				for (var i = 0, j = tilesCachedInView.length; i < j; i++) {
					cacheArrayInView[i] = tilesCachedInView[i];
				}
			} else if (cacheArray.length > 0) {
				for (var i = 0, j = cacheArray.length; i < j; i++) {
					var tile = cacheArray[i];
					// Filter list to tile in view unless backfill and not tierBackfillDynamic.
					if (tile && tile.t == tier && ((tier == tierBackfill && !tierBackfillDynamic) || (tile.c >= bBox.l && tile.c <= bBox.r && tile.r >= bBox.t && tile.r <= bBox.b))) {
						cacheArrayInView[cacheArrayInView.length] = cacheArray[i];
					}
				}
			}
			
			if (cacheArrayInView.length > 0) {
				self.validateView('redisplayCachedTiles-' + display.id, null, null, cacheArrayInView);

				if (drawMethod == 'centerOut') {
					// Draw from middle sorted array up & down to approximate drawing from center of view out.
					var arrayMidpoint = Math.floor(cacheArrayInView.length / 2);
					for (var i = arrayMidpoint, j = cacheArrayInView.length; i < j; i++) {
						displayTile(display, tier, cacheArrayInView[i]);						
						if (cacheArrayInView.length-i-1 != i) {
							displayTile(display, tier, cacheArrayInView[cacheArrayInView.length-i-1]);
						}
					}

				} else {				
					// Draw simple, first to last.
					for (var i = 0, j = cacheArrayInView.length; i < j; i++) {					
						displayTile(display, tier, cacheArrayInView[i]);
					}
				}

			} else {
				self.validateView('No cached tiles in view');
			}

			self.validateView('blankLine');
		}
	}

	function displayCacheDisplay (tier, cacheArray) {
		// In canvas browsers avoid blink of visible backfill as canvas is fully cleared
		// and redrawn by first drawing cached tiles from prior view to temp canvas.

		// Calculate tiles at edges of viewport display for current view.
		var bBox = self.getViewportDisplayBoundingBoxInTiles();

		// Synchronize transition canvas to collect cached tiles.
		syncTransitionCanvas();

		for (var i = 0, j = cacheArray.length; i < j; i++) {
			var tile = cacheArray[i];
			if (tile && tile.t == tier && (tier == tierBackfill || (tile.c >= bBox.l && tile.c <= bBox.r && tile.r >= bBox.t && tile.r <= bBox.b))) {
				displayTile(tC, tier, tile);
			}
		}
	}
	
	syncTransitionCanvas = function () {
		tC.width = vD.width;
		tC.height = vD.height;
		tS.width = vS.width;
		tS.height = vS.height;
		tS.left = vS.left;
		tS.top = vS.top;
		tCtx.restore();
		tCtx.save();
		tCtx.translate(displayCtrX, displayCtrY);
		tCtx.scale(tierScale, tierScale);
	}



	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
	//:::::::::::::::::::::::::::::::: TILE LOADING FUNCTIONS ::::::::::::::::::::::::::::::::
	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::

	function loadNewTiles (tileNamesArray, loadHandler, drawMethod, requester) {
		// For Zoomify Image Files (ZIF or PFF) loading is contingent on offset chunk having loaded.
		var reqValue = (typeof requester !== 'undefined' && requester !== null) ? '-' + requester : '';
		
		if (tileNamesArray.length > 0 ) {
			self.validateView('loadNewTiles' + reqValue, null, null, tileNamesArray);
			
			var loadStart = new Date().getTime();
			if (drawMethod == 'centerOut') {
				// Draw from middle sorted array up & down to approximate drawing from center of view out.
				var arrayMidpoint = Math.floor(tileNamesArray.length / 2);
				for (var i = arrayMidpoint, j = tileNamesArray.length; i < j; i++) {
					var tileName = tileNamesArray[i];
					if (tileName) {
						var tile = new Tile(tileName, requester);
						loadTile(tile, loadStart, loadHandler);
					}
					if (tileNamesArray.length-i-1 != i) {
						var tileName = tileNamesArray[tileNamesArray.length-i-1];
						if (tileName) {
							var tile = new Tile(tileName, requester);
							loadTile(tile, loadStart, loadHandler);
						}
					}
				}
			} else {
				// Draw simple, first to last.
				for (var i = 0, j = tileNamesArray.length; i < j; i++) {
					var tileName = tileNamesArray[i];
					if (tileName) {
						var tile = new Tile(tileName, requester);
						loadTile(tile, loadStart, loadHandler);
					}
				}
			}
			
			self.validateView('blankLine');
		} else {
			self.validateView('loadNewTiles' + reqValue, 'No new tiles requested');
		}
	}

	function Tile (name, requester) {
		// Values used by drawTileOnCanvas and drawTileInHTML.
		this.name = name;
		var tileVals = new TileCoords(name);
		this.t = tileVals.t;
		this.c = tileVals.c;
		this.r = tileVals.r;
		this.x = Math.floor(this.c * TILE_WIDTH);
		this.y = Math.floor(this.r * TILE_HEIGHT);
		this.image = null;
		this.alpha = 0;

		this.url = self.formatTilePath(this.t, this.c, this.r, requester);
		this.loadTime = null;

		// Values used only by drawTileInHTML.
		this.elmt = null;
		this.style = null;
	}
	
	function TileCoords (name) {
		this.t = parseInt(name.substring(0, name.indexOf('-')), 10);
		this.c = parseInt(name.substring(name.indexOf('-') + 1, name.lastIndexOf('-')), 10);
		this.r = parseInt(name.substring(name.lastIndexOf('-') + 1), 10);
	}

	this.formatTilePath = function (t, c, r, requester) {
		var tilePath;
		if (Z.tileSource == 'ZoomifyImageFile') {
			tilePath = formatTilePathZIF(t, c, r, requester);
		} else if (Z.tileSource == 'ZoomifyImageFolder') {
			tilePath = formatTilePathImageFolder(t, c, r, requester);
		}
		return tilePath;
	}

	// Tile path is actually image file path plus start and end byte positions in the ZIF file. This is used by
	// function loadImageByteRange to request tile image bytes.  Tile path is set to 'offsetLoading' if new
	// offset chunk must be loaded from ZIF to determine the start and end positions.
	function formatTilePathZIF (t, c, r, requester) {		
		// Set default values to control asynchronous tile, offset, and byte count loading.
		var tilePath = 'offsetLoading', tileOffset = 'loading', tileByteCount = 'loading';
		var index, chunkData;
		
		// Load offset to tile offsets if many or actual tile offset if just one.
		if (tierTileOffsetsCount[t] == 1) {
			tileOffset = tierTileOffsetsStart[t];

		} else {
			// Determine chunkID, chunkStart, chunkEnd, and offsetStartInChunk.
			var offsetValues = new OffsetChunkValues(t, c, r);
			
			// Determine if tile offset must be loaded or already has previously. If must download, minimize round-trips by downloading many at once.
			// Offset values are 64-bit values (eight bytes each). Add 12 only during IFD parsing (for the offset from the start of the IFD entry).
			var offsetTileRetry = offsetValues.chunkID + ',' + t +',' + c +',' + r + ',' + requester + ',' + 'offset';
			index = Z.Utils.arrayIndexOfObjectValue(tierTileOffsetChunks, 'chunkID', offsetValues.chunkID);
			if (index == -1) {
				
				self.validateView('formatTilePathZIF', offsetValues.chunkID + ',' + t +',' + c +',' + r + ',' + requester);
				
				if (Z.Utils.arrayIndexOf(tilesRetryNamesChunks, offsetTileRetry) == -1) {
					tilesRetryNamesChunks[tilesRetryNamesChunks.length] = offsetTileRetry;
				}
				tierTileOffsetChunks[tierTileOffsetChunks.length] = { chunkID:offsetValues.chunkID, chunk:'loading' };
				var netConnector = new Z.NetConnector();
				netConnector.loadByteRange(imagePath, offsetValues.chunkStart, offsetValues.chunkEnd, 'offset', null, offsetValues.chunkID);

			} else if (tierTileOffsetChunks[index].chunk == 'loading') {
				if (Z.Utils.arrayIndexOf(tilesRetryNamesChunks, offsetTileRetry) == -1) {
					tilesRetryNamesChunks[tilesRetryNamesChunks.length] = offsetTileRetry;
				}
				
			} else if (tierTileOffsetChunks[index].chunk != 'loading') {
				chunkData = tierTileOffsetChunks[index].chunk;
				tileOffset = Z.Utils.longValue(chunkData, offsetValues.offsetStartInChunk);
			}
		}

		// Load bytecount offsets if many, actual byte count if one, or concatenated & delimited byte counts if two.
		var bcChunkNumInTier, bcTileRetry;
		if (tierTileByteCountsCount[t] == 1) {
			tileByteCount = tierTileByteCountsStart[t];

		} else {
			var bcNumInTier = c + r * tierWInTiles[t];
			
			if (tierTileByteCountsCount[t] == 2) {
				var bcConcat = tierTileByteCountsStart[t];
				if (bcNumInTier == 0) {
					tileByteCount = bcConcat.substring(0, bcConcat.indexOf(','));
				} else {
					tileByteCount = bcConcat.substring(bcConcat.indexOf(',') + 1, bcConcat.length);
				}

			} else {
				// Determine chunkID, chunkStart, chunkEnd, and byteCountStartInChunk.
				var byteCountValues = new ByteCountChunkValues(t, c, r);
	
				// Determine if tile byte count must be loaded or already has previously. If must download, minimize round-trips by downloading many at once.
				// Byte counts are 32-bit values (four bytes each). Use Z.Utils.intValue for the byte counts (which only decodes four bytes).  Add 12 only during IFD parsing (for the offset from the start of the IFD entry).
				var bcTileRetry = byteCountValues.chunkID + ',' + t +',' + c +',' + r + ',' + requester + ',' + 'byteCount';
				index = Z.Utils.arrayIndexOfObjectValue(tierTileByteCountChunks, 'chunkID', byteCountValues.chunkID);
				if (index == -1) {
					if (Z.Utils.arrayIndexOf(tilesRetryNamesChunks, bcTileRetry) == -1) {
						tilesRetryNamesChunks[tilesRetryNamesChunks.length] = bcTileRetry;
					}
					tierTileByteCountChunks[tierTileByteCountChunks.length] = { chunkID:byteCountValues.chunkID, chunk:'loading' };
					var netConnector = new Z.NetConnector();
					netConnector.loadByteRange(imagePath, byteCountValues.chunkStart, byteCountValues.chunkEnd, 'byteCount', null, byteCountValues.chunkID);

				} else if (tierTileByteCountChunks[index].chunk == 'loading') {
					if (Z.Utils.arrayIndexOf(tilesRetryNamesChunks, bcTileRetry) == -1) {
						tilesRetryNamesChunks[tilesRetryNamesChunks.length] = bcTileRetry;
					}
					
				} else if (tierTileByteCountChunks[index].chunk != 'loading') {
					chunkData = tierTileByteCountChunks[index].chunk;			
					tileByteCount = Z.Utils.intValue(chunkData, byteCountValues.bcStartInChunk);
					
				}
			}
		}
		
		// Debug option:
		/*if ((tileOffset != 'loading' && isNaN(tileOffset)) || (tileByteCount != 'loading' && isNaN(tileByteCount))) {
			console.log(t + "-" + c + "-" + r + ": " + tileOffset + "  " + tileByteCount);
		}*/		
		
		// Add retry information to retry list. Chunk number can be offset or byte count chunk.
		// Return tile path for loadNewTiles or loadNewTilesRetry to download tiles.
		if (tileOffset != 'loading' && !isNaN(tileOffset) && tileByteCount != 'loading' && !isNaN(tileByteCount) ) {
			tilePath = imagePath + '?' + tileOffset.toString() + ','+ tileByteCount.toString();
		}
		return tilePath;
	}
	
	// Determine offset chunk needed, its size, start, and end, and limit size to number of offsets in tier of tile in request.
	function OffsetChunkValues (t, c, r) {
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

	// Determine byteCount chunk needed, its size, start, and end, and limit size to number of byteCounts in tier of tile in request.
	function ByteCountChunkValues (t, c, r) {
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

	function formatTilePathImageFolder (t, c, r, requester) {
		// URI for each tile includes image folder path, tile group subfolder name, and tile filename.
		var offset = r * tierWInTiles[t] + c;
		for (var i = 0; i < t; i++) { offset += tierTileCounts[i]; }
		var tileGroupNum = Math.floor(offset / TILES_PER_FOLDER);
		var tilePath = imagePath + '/' + 'TileGroup' + tileGroupNum + '/' + t + '-' + c + '-' + r + "." + Z.tileType;
		
		// DEV NOTE: Must cache-proof tile paths for old IE versions and if tile caching set off by resource change.
		// Implementing for all cases as precaution and monitoring for issue reports.  Implementing in function
		// formatTilePath rather than in call to it because excluding PFF (image file) and third party protocol
		// tile requests to avoid complications with server-side helper app or image server tile fulfillment.
		if ((Z.browser == Z.browsers.IE && Z.browserVersion < 9)|| TILES_CACHE_MAX == 0) {
			tilePath = Z.Utils.cacheProofPath(tilePath);
		}

		return tilePath;
	}

	function selectTilesRetryZIF (chunkID, type) {

		for(var i = 0, j = tilesRetryNamesChunks.length; i < j; i++) {
			var tilesRetryElements = tilesRetryNamesChunks[i].split(',');
			if (tilesRetryElements[0] == chunkID && tilesRetryElements[5] == type) {
				if (tilesRetryElements[4] !== undefined && tilesRetryElements[4] == 'image-display') {
					tilesRetryNames[tilesRetryNames.length] = tilesRetryElements[1] + '-' + tilesRetryElements[2] + '-' + tilesRetryElements[3]; // t,c,r
				} else if (tilesRetryElements[4] == 'image-backfill') {
					tilesBackfillRetryNames[tilesBackfillRetryNames.length] = tilesRetryElements[1] + '-' + tilesRetryElements[2] + '-' + tilesRetryElements[3]; // t,c,r
				}
				tilesRetryNamesChunks = Z.Utils.arraySplice(tilesRetryNamesChunks, i, 1);
				i--;
				j--;
			}
		}

		if (tilesRetryNames.length > 0) {
			tilesRetryNames.sort();
			tilesRetryNames = Z.Utils.arrayUnique(tilesRetryNames);
			self.validateView('selectTilesRetryZIF', tilesRetryNames);			
			loadNewTilesRetry(tilesRetryNames, onTileLoad, 'simple', 'image-display');
		}

		if (tilesBackfillRetryNames.length > 0) {
			tilesBackfillRetryNames.sort();
			tilesBackfillRetryNames = Z.Utils.arrayUnique(tilesBackfillRetryNames);
			loadNewTilesRetry(tilesBackfillRetryNames, onTileBackfillLoad, 'simple', 'image-backfill');
		}
	}

	function loadNewTilesRetry (tileNamesArray, loadHandler, drawMethod, requester) {
		var loadStart = new Date().getTime();

		for (var i = 0, j = tileNamesArray.length; i < j; i++) {
			var tile = null;
			var tileName = tileNamesArray[i];
			if (tileName) {
				tileNamesArray = Z.Utils.arraySplice(tileNamesArray, i, 1);

				i--;
				j--;
				index = Z.Utils.arrayIndexOfObjectValue(tilesRetry, 'name', tileName);
				if (index != -1) {
					tile = tilesRetry[index];
					tilesRetry = Z.Utils.arraySplice(tilesRetry, index, 1);
					tile.url = self.formatTilePath(tile.t, tile.c, tile.r, requester);
				} else {
					tile = new Tile(tileName, requester);
				}

				if (tile != null && tile.url.indexOf('NaN') == -1) {	
					self.validateView('loadNewTilesRetry', tile.name + '  ' + tile.url);			
					loadTile(tile, loadStart, loadHandler);
					
				} else if (tile.url.indexOf('NaN') == -1) {
					var messageDuration = parseInt(Z.Utils.getResource('ERROR_MESSAGEDURATIONMEDIUM'), 10);
					Z.Utils.showMessage(Z.Utils.getResource('ERROR_TILEPATHINVALID-ZIF') + tile.name + '.jpg', false, messageDuration, 'center', false);
				}
			}
		}
	}

	function skipTile (tile) {
		// Tiles to skip are tiles not captured at a particular position in an image at a particular resolution.  This
		// results from microscopy scanning to create a Zoomify Image File (ZIF) or Zoomify Pyramidal File (PFF) 
		// where only areas of primary interest are scanned at high resolution while in other areas the lower resolution 
		// backfill image tiles are allowed to show through. For these tiles, the PFF offset chunks will have a byte range 
		// for the tile that is 0 bytes in length. This approach results in more efficient storage and bandwidth use. 
		// Skipped tiles are not loaded but are added to tile cache to prevent redundant future loading attempts.

		// Debug option: Use next line to trace tiles not requested due to sparse PFF tile feature.
		// console.log('Tile skipped: ' + tile.name);

		cacheTile(tile);
		
		var tileName = tile.name;
		var index = Z.Utils.arrayIndexOf(tilesLoadingNames, tileName);
		if (index != -1) { tilesLoadingNames = Z.Utils.arraySplice(tilesLoadingNames, index, 1); }
		if (Z.tileSource == 'ZoomifyImageFile' || Z.tileSource == 'ZoomifyPFFFile') {
			var index2 = Z.Utils.arrayIndexOf(tilesRetryNames, tileName);
			if (index2 != -1) { tilesRetryNames = Z.Utils.arraySplice(tilesRetryNames, index2, 1); }
		}
		tilesInView[tilesInView.length] = tile;
		tilesInViewNames[tilesInViewNames.length] = tileName;
	}

	function loadTile (tile, loadTime, loadHandler) {
		// Asynchronously load tile and ensure handler function is called upon loading.
		var tileName = tile.name;
		if (tile.url.substr(0, 8) == 'skipTile') {
			skipTile(tile);
			
		} else if (tile.url == 'offsetLoading') {
			var index = Z.Utils.arrayIndexOfObjectValue(tilesRetry, 'name', tileName);
			if (index == -1) { tilesRetry[tilesRetry.length] = tile; }
			self.validateView('loadTileDelayForOffset', tileName);
			
		} else if (tile.url != 'offsetLoading') {
			var tileType = (loadHandler == onTileLoad) ? 'image-display' : 'image-backfill';
		
			// Load tile unless it is for frontfill but already loaded for backfill.
			var tilesCachedForBackfill = ((tile.t == backfillChoice0 && backfillTresholdCached0) || (tile.t == backfillChoice1 && backfillTresholdCached1) || (tile.t == backfillChoice2 && backfillTresholdCached2));
			if (!(tileType == 'image-display' && tilesCachedForBackfill)) {
				tile.loadTime = loadTime;
				self.validateView('loadTile-' + tileType, tileName);
				tileNetConnector.loadImage(tile.url, Z.Utils.createCallback(null, loadHandler, tile), tileType, tile);

				// DEV NOTE: This value returned by function for possible future storage and use.
				//tile.loading = tileNetConnector.loadImage(tile.url, Z.Utils.createCallback(null, loadHandler, tile), 'tile');
			}
		} 
	}

	function onTileLoad (tile, image) {
		if (tile && image) {
			tile.image = image;
			var tileName = tile.name;
			
			// Verify loading tile is still in loading list and thus still required.  Allows for
			// loading delays due to network latency or PFF header chunk loading.
			var index = Z.Utils.arrayIndexOf(tilesLoadingNames, tileName);
			if (index != -1) {			
				tilesLoadingNames = Z.Utils.arraySplice(tilesLoadingNames, index, 1);
				cacheTile(tile);
				
				// Also create current view tile collection for faster zoomAndPanToView function.
				if (Z.Utils.arrayIndexOf(tilesInViewNames, tileName) == -1) {
					tilesInViewNames[tilesInViewNames.length] = tileName;
					tilesInView[tilesInView.length] = tile;
				}

				// Draw tile with fade-in.
				if (!fadeInInterval) { fadeInInterval = window.setInterval(fadeInIntervalHandler, 50); }

				// Determine if all new tiles have loaded.
				tilesLoadingNamesLength = tilesLoadingNames.length;
				if (tilesLoadingNamesLength == 0) {

					// Fully clear and redraw viewport display if canvas in use. If using canvas browser,
					// display temporary transition canvas while display canvas is updated.
					if (Z.useCanvas && (TILES_CACHE_MAX > 0)) {
						if (!tierChanged) {
							redisplayCachedTiles(vD, tierCurrent, tilesCached, 'centerOut', false, '4. Updating view: all new tiles loaded');
						} else {
							displayCacheDisplay(tierCurrent, tilesCached);
							redisplayCachedTiles(vD, tierCurrent, tilesCached, 'canvasCopy', false, '4. Updating view: all new tiles loaded');
							var transitionTimer = window.setTimeout( function () { Z.Utils.clearDisplay(tC); }, 200);
							tierChanged = false;
						}
					}

					// Verify tiles cached in loaded list are under allowed maximum.
					validateCache();

					// Update value for toolbar progress display.
					tilesToLoadTotal = 0;
				}
				
				self.validateView('onTileLoad', tile.name, tile.loadTime);
				self.updateProgress(tilesToLoadTotal, tilesLoadingNamesLength); // Update loading tracking variable and also progress display if enabled.
			}
			
		} else if (typeof image === 'undefined' || image === null) {
			if (Z.mobileDevice) {
				console.log(Z.Utils.getResource('ERROR_TILEPATHINVALID') + tile.name + '.jpg');
			} else {
				console.log(Z.Utils.getResource('ERROR_TILEPATHINVALID') + tile.name + '.jpg');
			}
		}
	}

	function onTileBackfillLoad (tile, image) {
		if (tile && image) {
			tile.image = image;
			var tileName = tile.name;

			// Cache tile and move tile name from loading list to loaded list.
			tilesBackfillCached[tilesBackfillCached.length] = tile;
			var index = Z.Utils.arrayIndexOf(tilesBackfillCachedNames, tileName);
			if (index != -1) { tilesBackfillCachedNames = Z.Utils.arraySplice(tilesBackfillCachedNames, index, 1); }
			if (Z.tileSource == 'ZoomifyImageFile' || Z.tileSource == 'ZoomifyPFFFile') {
				var index2 = Z.Utils.arrayIndexOf(tilesBackfillRetryNames, tileName);
				if (index2 != -1) { tilesBackfillRetryNames = Z.Utils.arraySplice(tilesBackfillRetryNames, index2, 1); }
			}

			// No backfill fade-in necessary. Tiles precached and load behind main display or outside view area.
			tile.alpha = 1;

			// Draw tile if in current backfill tier, otherwise it will be drawn from cache when needed.
			if (tile.t == tierBackfill ) { displayTile(bD, tierBackfill, tile); }

			self.validateView('onTileBackfillLoad', tile.name);
			
			// DEV NOTE: this is key step for efficient initial loading.
			// If tile is also present in frontfill pass to handler for caching, tracking, filtering, and display.
			if (tile.t == tierCurrent) { 
				onTileLoad(tile, image);
			}

		} else if (typeof image === 'undefined' || image === null) {
			if (Z.mobileDevice) {
				console.log(Z.Utils.getResource('ERROR_TILEPATHINVALID') + tile.name + '.jpg');
			} else {
				Z.Utils.showMessage(Z.Utils.getResource('ERROR_TILEPATHINVALID') + tile.name + '.jpg');
			}
		}
	}

	function onTileLoadWhilePanning (tile, image) {
		if (tile && image) {
			tile.image = image;
			var tileName = tile.name;
			displayTile(vD, tierCurrent, tile);
		} else if (typeof image === 'undefined' || image === null) {
			if (Z.mobileDevice) {
				console.log(Z.Utils.getResource('ERROR_TILEPATHINVALID') + tile.name + '.jpg');
			} else {
				Z.Utils.showMessage(Z.Utils.getResource('ERROR_TILEPATHINVALID') + tile.name + '.jpg');
			}
		}
	}
	
	

	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
	//:::::::::::::::::::::::::::::::::: DRAWING FUNCTIONS ::::::::::::::::::::::::::::::::::
	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::

	function fadeInIntervalHandler (event) {
		var completeCount = 0;
		for (var i = 0, j = tilesInView.length; i < j; i++) {
			var tile = tilesInView[i];
			if (tile.t == tierCurrent) {
				if (fadeInStep != 0 && tile.alpha + fadeInStep < 1) {
					tile.alpha += fadeInStep;
				} else {
					tile.alpha = 1;
					completeCount++;
				}
				
				// DEV NOTE: Draws tiles in view if any tile new. Allows for loading delays but may draw redundantly on rapid small pans.
				// Debug option: console.log('Fading: ' + tile.name + '  alpha: ' + tile.alpha);
				displayTile(vD, tierCurrent, tile);

				if (completeCount >= j) {
					window.clearInterval(fadeInInterval);
					fadeInInterval = null;
					i = j;
				}
			} else {
				tilesInView = Z.Utils.arraySplice(tilesInView, i, 1);
				tilesInViewNames = Z.Utils.arraySplice(tilesInViewNames, i, 1);
				var index = Z.Utils.arrayIndexOf(tilesLoadingNames, tile.name);
				if (index != -1) { tilesLoadingNames = Z.Utils.arraySplice(tilesLoadingNames, index, 1); }
				j--;
			}
		}
	}

	function displayTile (display, tier, tile) {
		// Draw tile on screen using canvas or image elements as appropriate to browser support.  Apply
		// zoom of current tier to imageX and Y but do not apply scale of current tier as that scaling is function
		// of the context or container object. Do not display tile if tile has been skipped (see skipTile function notes).
		if (tile.url.substr(0, 8) != 'skipTile' && tile.image.width != 0 && tile.image.height != 0) {
						
			self.validateView('displayTile', tile.name);
			
			var x = tile.x;
			var y = tile.y;
			var tierCurrentZoomUnscaled = convertTierScaleToZoom(tier, 1);
			
			tierBackfillOversizeScale = convertZoomToTierScale(tierBackfillOversize, self.getZoom());
			var override = (tierBackfillOversizeScale > 8); // Slider snap or mousewheel can create need for oversize backfill before selectTier resets tierBackfillDynamic = true.
			if (Z.useCanvas) {				
				if (display == vD || display == tC || (display == bD && tierBackfillDynamic)) {
					x -= (Z.imageX * tierCurrentZoomUnscaled);
					y -= (Z.imageY * tierCurrentZoomUnscaled);
				} else if (display == oD && (tierBackfillDynamic  || override)) {
					var newVPImgCtrPt = self.calculateCurrentCenterCoordinates();
					x -= (newVPImgCtrPt.x * tierCurrentZoomUnscaled);
					y -= (newVPImgCtrPt.y * tierCurrentZoomUnscaled);
				}
				drawTileOnCanvas(display, tile, x, y);
				
			} else {
				var scale;
				if (display == vD) {
					x -= ((Z.imageX * tierCurrentZoomUnscaled) - (displayCtrX / tierScale));
					y -= ((Z.imageY * tierCurrentZoomUnscaled) - (displayCtrY / tierScale));
					scale = tierScale;
				} else {
					scale = tierBackfillScale;
				}
				drawTileInHTML(display, tile, x, y, scale);
			}				
		}
	}

	function drawTileOnCanvas (container, tile, x, y) {			
		// Debug option: Uncomment next two lines to display tile borders.
		//x += tile.c;
		//y += tile.r;

		var containerCtx = container.getContext('2d');

		if (Z.alphaSupported && tile.alpha < 1 && container.id != 'transitionCanvas' && (container.id.indexOf('oversizeDisplay') == -1)) {
			containerCtx.globalAlpha = tile.alpha;
		}

		containerCtx.drawImage(tile.image, x, y);
		
		if (Z.alphaSupported && tile.alpha < 1 && container.id != 'transitionCanvas' && container.id != 'oversizeDisplay') {
			containerCtx.globalAlpha = 1;
		}

		// If in debug mode 2, add tile name to tile.
		if (Z.debug == 2) { drawTileNameOnTile(container, tile.name, x, y, tierScale); }
	}

	function drawTileInHTML (container, tile, x, y, scale) {
		if (!tile.elmt) { 
			// Simple conditional above is OK because tile.elmt will not be numeric and thus not 0.
			tile.elmt = Z.Utils.createContainerElement('img');
			tile.elmt.onmousedown = Z.Utils.preventDefault; // Disable individual tile mouse-drag.
			Z.Utils.addEventListener(tile.elmt, 'contextmenu', Z.Utils.preventDefault);
			tile.elmt.src = tile.url;
			tile.style = tile.elmt.style;
			tile.style.position = 'absolute';
			Z.Utils.renderQuality (tile, Z.renderQuality);
			if (Z.cssTransformsSupported) { tile.style[Z.cssTransformProperty + 'Origin'] = '0px 0px'; }
		}
		if (tile.elmt.parentNode != container) { container.appendChild(tile.elmt); }
		var tS = tile.style;

		// Speed redraw by hiding tile to avoid drawing on each change (width, height, left, top).
		tS.display = 'none';

		if (Z.cssTransformsSupported) {
			// Backfill in non-IE browsers.
			tS[Z.cssTransformProperty] = ['matrix(', (tile.image.width / tile.elmt.width * scale).toFixed(8), ',0,0,', (tile.image.height / tile.elmt.height * scale).toFixed(8), ',', (x * scale).toFixed(8), Z.cssTransformNoUnits ? ',' : 'px,', (y * scale).toFixed(8), Z.cssTransformNoUnits ? ')' : 'px)'].join('');
		} else {
			// Backfill and frontfill in IE without canvas support.
			tS.width = (tile.image.width * scale) + 'px';
			tS.height = (tile.image.height * scale) + 'px';
			tS.left = (x * scale) + 'px';
			tS.top = (y * scale) + 'px';
		}

		// Unhide tile.
		tS.display = 'inline-block';

		// Set alpha to fade-in tile if supported.
		Z.Utils.setOpacity(tile, tile.alpha);

		// Debug option: Uncomment next two lines to display tile borders.
		//tile.elmt.style.borderStyle = 'solid';
		//tile.elmt.style.borderWidth = '1px';
	}


	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
	//::::::::::::::::::: CALCULATION & CONVERSION FUNCTIONS ::::::::::::::::::::::::::::::::
	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::

	this.getClickCoordsAtZoom = function (event, zoom) {
		var imageClickPt = this.getClickCoordsInImage(event, zoom);
		var imageX = imageClickPt.x;
		var imageY = imageClickPt.y;
		var zoomedX = imageX * zoom;
		var zoomedY = imageY * zoom;
		var zoomedClickPt = new Z.Utils.Point(zoomedX, zoomedY);
		return zoomedClickPt;
	}
	
	this.getClickCoordsInImage = function (event, zoom, mPt) {
		var event = Z.Utils.event(event);
		var imageClickPt = null;
		if (event) {				
			var eventType = event.type;
			if (typeof mPt === 'undefined' || mPt === null) {
				if (eventType == 'touchstart' || eventType == 'touchend' || eventType == 'touchcancel') {
					touch = Z.Utils.getFirstTouch(event);
					if (typeof touch !== 'undefined') {
						target = touch.target;
						mPt = new Z.Utils.Point(touch.pageX, touch.pageY);
					}
				} else {
					target = Z.Utils.target(event);
					relatedTarget = Z.Utils.relatedTarget(event);
					mPt = Z.Utils.getMousePosition(event);
				}
			}
			if (typeof mPt !== 'undefined' && mPt !== null) {
				var viewportClickPt = convertPageCoordsToViewportCoords(mPt.x, mPt.y);
				imageClickPt = convertViewportCoordsToImageCoords(viewportClickPt.x, viewportClickPt.y, zoom);
			}
		}
		return imageClickPt;
	}
	
	function getClickZoomCoords3DAsString (event) {
		var event = Z.Utils.event(event);
		var zVal = self.getZoom();
		var clickPt = self.getClickCoordsInImage(event, zVal);
		var xString = Math.round(clickPt.x).toString();
		var yString = Math.round(clickPt.y).toString();
		var zString = (Math.round(zVal * 1000)/10).toString();
		var coordsString = 'X="' + xString + '"   Y="' + yString + '"   ZOOM="' + zString + '"';
		
		return coordsString;
	}

	this.getClickZoomCoords3D = function (event, pageClickPt, tCurrent, tScale, dblClick) {
		// Set condition for zooming in or out by more than one tier.
		var tierSkipThreshold = parseFloat(Z.Utils.getResource('DEFAULT_CLICKZOOMTIERSKIPTHRESHOLD'));
		
		// Calculate image coordinates of click and set default target zoom.
		var viewportClickPt = convertPageCoordsToViewportCoords(pageClickPt.x, pageClickPt.y);
		var imageClickPt = convertViewportCoordsToImageCoords(viewportClickPt.x, viewportClickPt.y, Z.imageZ);
		var targetZ = convertTierScaleToZoom(tCurrent, tScale);
		var isAltKey = event.altKey;

 		// Calculate target zoom for next or prior tier. If very close to next tier, skip over it.
		if (!dblClick) {
			// Zoom-in.
			if (!isAltKey) {
				// Zoom-in to next tier.
				if (tScale < 1 - tierSkipThreshold) {
					targetZ = convertTierScaleToZoom(tCurrent, 1);
				} else if (tCurrent < tierCount - 1) {
					targetZ = convertTierScaleToZoom(tCurrent + 1, 1);
				}
				
			} else { 
				// Zoom-in to 100%.
				targetZ = 1;
			}
			
		} else{
			// Zoom-out.
			if (!isAltKey) {
				// Scale current tier to zoom-to-fit, or current tier to 1, or prior tier to 1.
				var zFitScale = convertZoomToTierScale(tCurrent, Z.fitZ); 
				if (tScale - zFitScale < tierSkipThreshold) {
					targetZ = Z.fitZ;
				} else if (tScale > 1 + tierSkipThreshold) {
					targetZ = convertTierScaleToZoom(tCurrent, 1);
				} else if (tCurrent > 0) {
					targetZ = convertTierScaleToZoom(tCurrent - 1, 1);
				}
				
			} else { 
				// Zoom-out to zoom-to-fit.
				targetZ = Z.fitZ;			
			}
		}

		return new Z.Utils.Point3D(imageClickPt.x, imageClickPt.y, targetZ);
	}

	this.calculateCurrentCenterCoordinates = function (viewportPt, z, r) {
		if (typeof viewportPt === 'undefined' || viewportPt === null) {
			var viewportPt = new Z.Utils.Point(parseFloat(cS.left), parseFloat(cS.top));
		}
		if (typeof r === 'undefined' || r === null) { r = Z.imageR; }
		if (r < 0) { r += 360; } // Ensure positive values.
		if (typeof z === 'undefined' || z === null) { z = self.getZoom(); }

		// Calculate change in position.
		var deltaX = viewportPt.x - displayL;
		var deltaY = viewportPt.y - displayT;
		var deltaScaledX = deltaX / z;
		var deltaScaledY = deltaY / z;

		// Adjust for rotation.
		var currentX, currentY;
		switch(r) {
			case 0:
				currentX = Z.imageX - deltaScaledX;
				currentY = Z.imageY - deltaScaledY;
				break;
			case 90:
				currentX = Z.imageX - deltaScaledY;
				currentY = Z.imageY + deltaScaledX;
				break;
			case 180:
				currentX = Z.imageX + deltaScaledX;
				currentY = Z.imageY + deltaScaledY;
				break;
			case 270:
				currentX = Z.imageX + deltaScaledY;
				currentY = Z.imageY - deltaScaledX;
				break;
		}
		return new Z.Utils.Point(currentX, currentY);
	}

	this.getViewportDisplayBoundingBoxInTiles = function (tier, viewportOnly) {
		// Get bounding box in image tiles for current view. Use tier parameter to current or backfill tier. 
		// Use viewportOnly parameter to narrow bounds to view area, excluding pan buffer.
		if (typeof tier === 'undefined' || tier === null) { tier = tierCurrent; }
		if (typeof viewportOnly === 'undefined' || viewportOnly === null) { viewportOnly = false; }
		return new BoundingBoxInTiles(self.getViewportDisplayBoundingBoxInPixels(viewportOnly), tier);
	}

	this.getViewportDisplayBoundingBoxInPixels = function (viewportOnly) {
		// Get bounding box coordinates in image pixels for current view plus pan buffer border area.

		// Allow for pan in progress via movement of display.
		var canvasOffsetL = parseFloat(cS.left) - displayL;
		var canvasOffsetT = parseFloat(cS.top) - displayT;

		// Allow for CSS scaling calculations.
		if (Z.useCanvas) {
			var cssScale = parseFloat(cS.width) / cD.width;
			canvasOffsetL /= cssScale;
			canvasOffsetT /= cssScale;
		}

		// Convert offset pixels of any pan in progress to image pixels.
		var currentZ = self.getZoom();
		if (canvasOffsetL != 0) { canvasOffsetL /= currentZ; }
		if (canvasOffsetT != 0) { canvasOffsetT /= currentZ; }

		var x = Z.imageX - canvasOffsetL;
		var y = Z.imageY - canvasOffsetT;
		
		if (viewportOnly) {
			var left = -(viewW / 2);
			var top = viewW / 2;
			var right = -(viewH / 2);
			var bottom = (viewH / 2);
		} else {
			var left = -(displayW / 2);
			var top = displayW / 2;
			var right = -(displayH / 2);
			var bottom = displayH / 2;
		}

		return new BoundingBoxInPixels(x, y, left, top, right, bottom, currentZ);
	}

	function BoundingBoxInTiles (pixelsBoundingBox, tier) {
		// Caculate edges of view in image tiles of the current tier.
		var tierCurrentZoomUnscaled = convertTierScaleToZoom(tier, 1);
		var viewTileL = Math.floor(pixelsBoundingBox.l * tierCurrentZoomUnscaled / TILE_WIDTH);
		var viewTileR = Math.floor(pixelsBoundingBox.r * tierCurrentZoomUnscaled / TILE_WIDTH);
		var viewTileT = Math.floor(pixelsBoundingBox.t * tierCurrentZoomUnscaled / TILE_HEIGHT);
		var viewTileB = Math.floor(pixelsBoundingBox.b * tierCurrentZoomUnscaled / TILE_HEIGHT);

		// Constrain edge tile values to existing columns and rows.
		if (viewTileL < 0) { viewTileL = 0; }
		if (viewTileR > tierWInTiles[tier] - 1) { viewTileR = tierWInTiles[tier] - 1; }
		if (viewTileT < 0) { viewTileT = 0; }
		if (viewTileB > tierHInTiles[tier] - 1) { viewTileB = tierHInTiles[tier] - 1; }

		this.l = viewTileL;
		this.r = viewTileR;
		this.t = viewTileT;
		this.b = viewTileB;
	}

	function BoundingBoxInPixels (x, y, vpPixelsLeft, vpPixelsRight, vpPixelsTop, vpPixelsBottom, zoom) {
		// Convert any bounding box from viewport pixels to image pixels.
		this.l = x + vpPixelsLeft / zoom;
		this.r = x + vpPixelsRight / zoom;
		this.t = y + vpPixelsTop / zoom;
		this.b = y + vpPixelsBottom / zoom;
	}

	// Returns coordinates within visible display area.
	function convertPageCoordsToViewportCoords (pagePixelX, pagePixelY) {
		var vpPixelX = pagePixelX - Z.Utils.getElementPosition(Z.ViewerDisplay).x;
		var vpPixelY = pagePixelY - Z.Utils.getElementPosition(Z.ViewerDisplay).y;
		return new Z.Utils.Point(vpPixelX, vpPixelY);
	}

	// Returns coordinates within viewport display object including visible display area and out of view pan buffer area. 
	function convertPageCoordsToViewportDisplayCoords (pagePixelX, pagePixelY) {
		var viewportClickPt = convertPageCoordsToViewportCoords(pagePixelX, pagePixelY);
		var psPt = Z.Utils.getPageScroll();
		var vpdPixelX = viewportClickPt.x - displayL + psPt.x;
		var vpdPixelY = viewportClickPt.y - displayT + psPt.y;		
		return new Z.Utils.Point(vpdPixelX, vpdPixelY);
	}

	function convertViewerCoordsToImageCoords (displayX, displayY, z, r) {
		if (typeof z === 'undefined' || z === null) { z = Z.imageZ; }
		if (typeof r === 'undefined' || r === null) { r = Z.imageR; }
		if (r < 0) { r += 360; } // Ensure positive values.

		// Adjust for display offset relative to view area.
		var displayDeltaX = displayL - displayX;
		var displayDeltaY = displayT - displayY;

		// Scale delta to convert from viewport to image coordinates.
		var imageDeltaX = displayDeltaX / z;
		var imageDeltaY = displayDeltaY / z;

		// Combine with current image position to get image coordinates.
		var imageX, imageY;
		switch(r) {
			case 0:
				imageX = Z.imageX + imageDeltaX;
				imageY = Z.imageY + imageDeltaY;
				break;
			case 90:
				imageX = Z.imageX + imageDeltaY;
				imageY = Z.imageY - imageDeltaX;
				break;
			case 180:
				imageX = Z.imageX - imageDeltaX;
				imageY = Z.imageY - imageDeltaY;
				break;
			case 270:
				imageX = Z.imageX - imageDeltaY;
				imageY = Z.imageY + imageDeltaX;
				break;
		}
		return new Z.Utils.Point(imageX, imageY);
	}

	function convertImageCoordsToViewerCoords (imageX, imageY, z, r) {
		if (typeof z === 'undefined' || z === null) { z = Z.imageZ; }
		if (typeof r === 'undefined' || r === null) { r = Z.imageR; }
		if (r < 0) { r += 360; } // Ensure positive values.

		// Remove current image position to get viewer coordinates.
		var imageDeltaX, imageDeltaY;
		switch(r) {
			case 0:
				imageDeltaX = imageX - Z.imageX;
				imageDeltaY = imageY - Z.imageY;
				break;
			case 90:
				imageDeltaX = Z.imageY - imageY;
				imageDeltaY = imageX - Z.imageX;
				break;
			case 180:
				imageDeltaX = Z.imageX - imageX;
				imageDeltaY = Z.imageY - imageY;
				break;
			case 270:
				imageDeltaX = imageY - Z.imageY;
				imageDeltaY = Z.imageX - imageX;
				break;
		}

		// Scale delta to convert from viewport to image coordinates.
		var displayDeltaX = imageDeltaX * z;
		var displayDeltaY = imageDeltaY * z;

		// Adjust for display offset relative to view area.
		var displayX = displayL - displayDeltaX;
		var displayY = displayT - displayDeltaY;

		return new Z.Utils.Point(displayX, displayY);
	}

	function convertViewportCoordsToImageCoords (viewportX, viewportY, z, r) {
		if (typeof z === 'undefined' || z === null) { z = Z.imageZ; }
		if (typeof r === 'undefined' || r === null) { r = Z.imageR; }
		if (r < 0) { r += 360; } // Ensure positive values.

		// Calculate current viewport center.
		var viewportCtrX = parseFloat(cS.left) + displayCtrX;
		var viewportCtrY = parseFloat(cS.top) + displayCtrY;

		// Calculate delta of input values from viewport center.
		var viewportDeltaX = viewportX - viewportCtrX;
		var viewportDeltaY = viewportY - viewportCtrY;

		// Correct coordinates for freehand drawing and polygon editing.
		if (Z.imageR != 0) {
			viewportClickPt = Z.Utils.rotatePoint(viewportDeltaX, viewportDeltaY, r);
			viewportDeltaX = viewportClickPt.x;
			viewportDeltaY = viewportClickPt.y;
		}

		// Scale delta to convert from viewport to image coordinates.
		var imageDeltaX = viewportDeltaX / z;
		var imageDeltaY = viewportDeltaY / z;

		// Combine with current image position to get image coordinates.
		var imageX = Z.imageX + imageDeltaX;
		var imageY = Z.imageY + imageDeltaY;

		return new Z.Utils.Point(imageX, imageY);
	}

	function convertImageCoordsToViewportCoords (imageX, imageY, z, r) {
		if (typeof z === 'undefined' || z === null) { z = Z.imageZ; }
		if (typeof r === 'undefined' || r === null) { r = Z.imageR; }
		if (r < 0) { r += 360; } // Ensure positive values.

		// Calculate delta of input values from current image position.
		var imageDeltaX = imageX - Z.imageX;
		var imageDeltaY = imageY - Z.imageY;

		// Scale delta to convert from image to viewport coordinates.
		var viewportDeltaX = imageDeltaX * z;
		var viewportDeltaY = imageDeltaY * z;

		// Correct coordinates for click-zoom, alt-click-zoom, and click-pan.
		if (Z.imageR != 0) {
			viewportClickPt = Z.Utils.rotatePoint(viewportDeltaX, viewportDeltaY, -r);
			viewportDeltaX = viewportClickPt.x;
			viewportDeltaY = viewportClickPt.y;
		}
		
		// Calculate current viewport center.
		var viewportCtrX = parseFloat(cS.left) + displayCtrX;
		var viewportCtrY = parseFloat(cS.top) + displayCtrY;
		
		// Convert display current to viewport target.
		var viewportX = viewportDeltaX + viewportCtrX;
		var viewportY = viewportDeltaY + viewportCtrY;

		return new Z.Utils.Point(viewportX, viewportY);
	}

	function convertImageCoordsToViewportEdgeCoords (imageX, imageY, z, r) {
		if (typeof z === 'undefined' || z === null) { z = Z.imageZ; }
		if (typeof r === 'undefined' || r === null) { r = Z.imageR; }
		if (r < 0) { r += 360; } // Ensure positive values.

		// Calculate delta of input values from current image position.
		var imageDeltaX = Z.imageX - imageX;
		var imageDeltaY = Z.imageY - imageY;

		// Scale delta to convert from image to viewport coordinates.
		var viewportDeltaX = imageDeltaX * z;
		var viewportDeltaY = imageDeltaY * z;

		// Correct coordinates for click-zoom, alt-click-zoom, and click-pan.
		if (Z.imageR != 0) {
			viewportClickPt = Z.Utils.rotatePoint(viewportDeltaX, viewportDeltaY, -r);
			viewportDeltaX = viewportClickPt.x;
			viewportDeltaY = viewportClickPt.y;
		}

		// Convert display current to viewport target.
		var displayTargetL = displayL + viewportDeltaX;
		var displayTargetT = displayT + viewportDeltaY;

		return new Z.Utils.Point(displayTargetL, displayTargetT);
	}
	
	this.calculateZoomToFit = function (targetR) {
		// Determine zoom to exactly fit image within viewport.
		
		// Alternative creates space around image for annotating.
		//var marginPercent = 1.2;
		//return ((Z.imageW * marginPercent) / (Z.imageH * marginPercent) > viewW / viewH) ? viewW / (Z.imageW * marginPercent) : viewH / (Z.imageH * marginPercent);

		var zoomToFitValue = (Z.imageW / Z.imageH > viewW / viewH) ? viewW / Z.imageW : viewH / Z.imageH;
		if (targetR == 90 || targetR == 270) {
			zoomToFitValue = (Z.imageW / Z.imageH > viewW / viewH) ? viewW / Z.imageH : viewH / Z.imageW;
		}
			
		return zoomToFitValue;
	}
	
	this.convertTierScaleToZoom = function (tier, scale) {
		var zoom = convertTierScaleToZoom(tier, scale);
		return zoom;
	}

	function convertTierScaleToZoom (tier, scale) {
		var zoom = scale * (tierWs[tier] / Z.imageW);
		return zoom;
	}

	function convertZoomToTierScale (tier, zoom) {
		var scale = zoom / (tierWs[tier] / Z.imageW);
		return scale;
	}



	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
	//:::::::::::::::::::::::::::::: CONSTRAIN & SYNC FUNCTIONS :::::::::::::::::::::::::::
	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::

	function constrainPan (x, y, newZ, newR, input) {
		// Limit target pan coordinates (view, setView, zoomAndPanToView) or new
		// display container position (mouse, touch, navigator, key, slider-zoom).

		if (Z.constrainPan) {
			newR = Math.round(newR); // Ensure comparisons below are exact. 
			var targetL = x, targetT = y;

			// Validate input values.
			var z = (typeof newZ !== 'undefined' && newZ !== null) ? newZ : Z.imageZ;
			var r = (typeof newR !== 'undefined' && newR !== null) ? newR : Z.imageR;
			if (r < 0) { r += 360; } // Ensure positive values.
			var offsetPt = Z.Utils.getDisplayPositionRotated(cS, r);
			var iW = Z.imageW;
			var iH = Z.imageH;
			var vW = viewW;
			var vH = viewH;
			var iWz = Math.round(iW * z);
			var iHz = Math.round(iH * z);

			// Convert viewer offsets to image center of view pixels.
			if (input == 'container') {
				var imagePt = convertViewerCoordsToImageCoords(x, y, z, r);
				x = imagePt.x;
				y = imagePt.y;
			}
			
			// Allow image to be panned until trailing edge centers in display area.
			var panFitH = (Z.constrainPanStrict) ? 0 : vW / 2 / z;
			var panFitV = (Z.constrainPanStrict) ? 0 : vH / 2 / z;

			// Calculate center point pan boundaries.
			var boxL = (vW + offsetPt.y) / 2 / z - panFitH;
			var boxR = iW - (vW + offsetPt.y) / 2 / z + panFitH;
			var boxT = (vH + offsetPt.x) / 2 / z - panFitV;
			var boxB = iH - (vH + offsetPt.x) / 2 / z + panFitV;

			// Determine if zoomed in or out.
			var zoomedInHorizontal = (((r == 0 || r == 180) && (iWz > vW)) || ((r == 90 || r == 270) && (iWz > vH)));
			var zoomedInVertical = (((r == 0 || r == 180) && (iHz > vH)) || ((r == 90 || r == 270) && (iHz > vW)));

			// Default pan constraint limits trailing edge of image to center of display. Strict constraint limits trailing 
			// edge of image to far edge of display if zoomed in, and centers image in display if zoomed out.
			if (zoomedInHorizontal || !Z.constrainPanStrict) {
				x = (x <= boxL) ? boxL : (x >= boxR) ? boxR : x;
			} else {
				x = iW / 2;
			}
			if (zoomedInVertical || !Z.constrainPanStrict) {
				y = (y <= boxT) ? boxT : (y >= boxB) ? boxB : y;
			} else {
				y = iH / 2;
			}

			// Convert from image center to display upper left coordinates.
			if (input == 'container') {
				var viewerPt = convertImageCoordsToViewerCoords(x, y, z, r);
				x = viewerPt.x;
				y = viewerPt.y;
			}
			
			// Validate pan constraint callback.
			if (x != targetL || y != targetT) { Z.Utils.validateCallback('panConstrained'); }
		}		

		return new Z.Utils.Point(x, y);
	}

	function constrainZoom (z) {
		// Ensure image is not zoomed beyond specified min and max values.		
		if (z > Z.maxZ) {
			z = Z.maxZ;
			Z.Utils.validateCallback('zoomConstrainedMax');
		} else if (z < Z.minZ) {
			z = Z.minZ;
			Z.Utils.validateCallback('zoomConstrainedMin');
		}				
		return z;
	}

	function constrainRotation (targetR) {
		// Constrain to integer values in increments of 90 or -90 degrees.
		var newR = Math.round(Math.abs(targetR) / 90) * 90 * Z.Utils.getSign(targetR);

		// Constrain to 0 to 359 range. Reset display at constraints to avoid backspin.
		if (newR <= -360) {
			newR += 360;
		} else if (newR >= 360) {
			newR -= 360;
		}

		return newR;
	}

	function syncToolbarSliderToViewport () {
		// Set toolbar slider button position.
		if (Z.ToolbarDisplay && Z.Toolbar.getInitialized()) {
			var currentZ = self.getZoom();
			Z.Toolbar.syncSliderToViewport(currentZ);
		}
		Z.Utils.validateCallback('viewZoomingGetCurrentZoom');
	}

	function syncNavigatorToViewport () {
		// Set navigator rectangle size and position.
		if (Z.Navigator && Z.Navigator.getInitialized()) {
			Z.Navigator.syncToViewport();
		}
	}

	function syncRulerToViewport (reset) {
		// Set ruler scale bar text.
		if (Z.Ruler && Z.Ruler.getInitialized()) {
			Z.Ruler.syncToViewport(reset);
		}
	}

	this.syncViewportToNavigator = function (newVPImgCtrPt) {
		var r = Z.imageR;
		if (r < 0) { r += 360; } // Ensure positive values.
		var constrainedPt = constrainPan(newVPImgCtrPt.x, newVPImgCtrPt.y, Z.imageZ, r, 'image');
		var zX = Z.imageX;
		var zY = Z.imageY;
		var nX = constrainedPt.x;
		var nY = constrainedPt.y;

		// Allow for rotation.
		var rdX = dX = zX - nX;
		var rdY = dY = zY - nY;
		if (r != 0) {
			if (r == 90) {
				rdX = -dY;
				rdY = dX;
			} else if (r == 180) {
				rdX = -dX;
				rdY = -dY;
			} else if (r == 270) {
				rdX = dY;
				rdY = -dX;
			}
		}

		// Allow for prior display scaling and default offset.
		var deltaX = rdX * Z.imageZ;
		var deltaY = rdY * Z.imageZ;
		var newX = deltaX + displayL;
		var newY = deltaY + displayT;

		// Sync viewport display to navigator rectangle.
		cS.left = newX + 'px';
		cS.top = newY + 'px';
		
		if (oD && tierBackfillDynamic && (Z.mobileDevice || (Math.abs(deltaX) > (viewW / 2) || Math.abs(deltaY) > (viewH / 2)))) {
			redisplayCachedTiles(oD, tierBackfillOversize, tilesBackfillCached, 'simple', false, 'Updating backfill oversize display');
		}
	}
	
	
	
	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
	//:::::::::::::: VALIDATION FUNCTIONS CACHE, VIEW, AND PROGRESS :::::::::::::::::
	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::

	// Tiles and tile names added to end of cache arrays or moved to end if already included.
	function cacheTile (tile) {
		if (TILES_CACHE_MAX > 0) {
			var index = Z.Utils.arrayIndexOf(tilesCachedNames, tile.name);
			if (index != -1) {
				tilesCachedNames = Z.Utils.arraySplice(tilesCachedNames, index, 1);
				tilesCached = Z.Utils.arraySplice(tilesCached, index, 1);
			}
			tilesCachedNames[tilesCachedNames.length] = tile.name;
			tilesCached[tilesCached.length] = tile;
		}		
		// Debug option: console.log(tilesCached.length + '  ' + tilesCached[tilesCached.length - 1].name + '  ' + tilesCachedNames.length + '  ' + tilesCachedNames[tilesCachedNames.length - 1]);
	}
	
	// Verify cached tiles less than maximum permitted by resourced constant. Approach assumes cache arrays are filled in sync and never sorted so orders match.
	function validateCache () {
		while (tilesCachedNames.length > TILES_CACHE_MAX && tilesCached.length > TILES_CACHE_MAX) {
			tilesCachedNames = Z.Utils.arraySplice(tilesCachedNames, 0, 1);
			tilesCached = Z.Utils.arraySplice(tilesCached, 0, 1);
		}
	}
			
	// Update progress indicator in toolbar.
	this.updateProgress = function (total, current) {
		Z.updateViewPercent = calculateProgressPercent(total, current);
		if (Z.ToolbarDisplay && Z.Toolbar.getInitialized()) { Z.Toolbar.updateProgress(total, current); }
	}

	function calculateProgressPercent (total, current) {
		if (total == 0 && current == 0) {
			// Debug option: console.log('loadingTilesComplete');
			Z.Utils.validateCallback('loadingTilesComplete');
			Z.Utils.validateCallback('loadingTilesCompleteGetLabelIDs');
		} else {
			var percentComplete = Math.round(100 - (current / total) * 100);
			return Math.round(percentComplete / 10);
		}
	}
	
	 // Validate display tile loading and drawing and display debug information if parameter set.
	this.validateView = function (step, infoTxt, infoNum, dataArr) {
		var infoNumber = (typeof infoNum !== 'undefined' && infoNum !== null) ? infoNum : null;
		var infoText = (infoTxt !== null) ? infoTxt : '';
		
		// Calculate tracking values. DEV NOTE: Backfill tiles not included in current implementation for simplicity and clarity.
		switch (step) {
			case 'tilesToDisplay' :
				tilesToDisplay = infoNumber;
				tilesInCache = 0;
				tilesRequested = 0;
				tilesLoaded = 0;
				tilesDisplayed = 0;
				tilesWaiting = infoNumber;
				tilesTimeElapsed = 0;
				tilesTimeStart = new Date().getTime();
				tileLoadsPerSecond = 0;
				window.clearTimeout(validateViewTimer);
				validateViewTimer = null;
				validateViewTimer = window.setTimeout( validateViewTimerHandler, validateViewDelay);
				break;
			case 'tilesInCache' :
				tilesInCache = infoNumber;
				break;
			case 'loadTile-image-display' :
				tilesRequested += 1;
				break;
			case 'onTileLoad' :
				tilesLoaded += 1;
				var timeNow = new Date().getTime();
				tilesTimeElapsed = (timeNow - infoNumber) / 1000; // Seconds.
				tileLoadsPerSecond = tilesLoaded / tilesTimeElapsed;
				break;
			case 'displayTile' :
				// Increment displayed tiles counter and decrement waiting tiles counter and
				// ensure no duplicate counting for redisplays by removing from display list.
				var nameIndex = Z.Utils.arrayIndexOf(tilesDisplayingNames, infoText);
				if (nameIndex !== -1) {
					tilesDisplayingNames.splice(nameIndex, 1);
					tilesDisplayed += 1;
					tilesWaiting -= 1;
				}
				break;
		}
	}

	function validateViewTimerHandler () {
		window.clearTimeout(validateViewTimer);
		validateViewTimer = null;
		
		var timeNow = new Date().getTime();
		tilesTimeElapsed = ((timeNow - tilesTimeStart) / 1000); // Seconds.
		
		var loadsExpected = (tileLoadsPerSecond * tilesTimeElapsed);
		var loadingDelay = (tilesWaiting && (tilesLoaded < loadsExpected));	
		var displayDelay = (tilesWaiting && (tilesLoaded >= tilesRequested));	
		
		// Validate speed values.
		if (tilesWaiting > 0) {
			if (validateViewRetryCounter < validateViewRetryLimit) {
				if (loadingDelay || displayDelay) {
					validateViewRetryCounter += 1;
					self.updateView(true);
				} else {
					validateViewTimer = window.setTimeout( validateViewTimerHandler, validateViewDelay);			
				}
			} else {
				console.log(Z.Utils.getResource('ERROR_VALIDATEVIEW'));
			}
			
		} else {
			validateViewRetryCounter = 0;
			
			// Debug option: console.log('viewUpdateComplete - time elapsed: ' + tilesTimeElapsed);
			Z.Utils.validateCallback('viewUpdateComplete');
			Z.Utils.validateCallback('viewUpdateCompleteGetLabelIDs');
		}
	}
	
	

	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
	//:::::::::::::::::::::::::::::::::: INTERACTION FUNCTIONS :::::::::::::::::::::::::::::::
	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::

	// DEV NOTES: Variable Z.imageR updated during implementation of rotation rather than
	// once in updateView. This differs from updating of variables Z.imageX/Y/Z. Comparison of 
	// approaches in progress. Variable Z.preventDupCall set to ensure values set by call in reset 
	// function are not overridden by duplicated call in updateView function. Rounding required 
	// because rotation functions currently support exact 90 degree increments only.
	function recordPriorViewCoordinates (called) {
		if (!Z.preventDupCall) {
			Z.priorX = Z.imageX;
			Z.priorY = Z.imageY;
			Z.priorZ = Z.imageZ;
			Z.priorR = Math.round(Z.imageR);
		}
		Z.preventDupCall = (typeof called !== 'undefined' && called !== null);
	}

	this.setView =  function (x, y, z, r, callback, override) {
		view(x, y, z, r, callback, override);
	}
		
	// View assignment function.
	function view (x, y, z, r, callback, override) {
		if (!override) { self.zoomAndPanAllStop(); }
		if (Z.maskingSelection && Z.maskClearOnUserAction) { self.clearMask(); }

		// Validate coordinate values.
		if (typeof x === 'undefined' || x === null) { x = (Z.imageW / 2); }
		if (typeof y === 'undefined' || y === null) { y = (Z.imageH / 2); }
		if (typeof z === 'undefined' || z === null) {
			z = Z.fitZ;
		} else if (z > 1) {
			z = z / 100;
		}
		if (typeof r === 'undefined' || r === null) { r = Z.imageR; }

		// Constrain coordinate values.
		z = constrainZoom(z);
		r = constrainRotation(r);
		var constrainedPt = constrainPan(x, y, z, r, 'image');
		
		// Assign coordinate values.
		Z.imageX = constrainedPt.x;
		Z.imageY = constrainedPt.y;
		Z.imageZ = z;

		// Apply coordinate values.
		if (r != Z.imageR) { Z.Utils.rotateElement(cS, r); }
		Z.imageR = r;
		self.updateView(true);
		if (typeof callback === 'function') { callback(); }
	}

	this.zoom =  function (zoomDir) {
		// Avoid redundant calls resulting in redundant updateView calls below.
		if (zoomDir == 'stop' && Z.zooming == 'stop') { return; }
		
		switch(zoomDir) {
			case 'out' :
				if (zoomVal >= 0) { zoomVal -= zoomStepDistance; }
				break;
			case 'in' :
				if (zoomVal <= 0) { zoomVal += zoomStepDistance; }
				break;
			case 'stop' :
				zoomVal = 0;
				break;
		}
		Z.zooming = (zoomVal == 0) ? 'stop' : ((zoomVal > 0) ? 'in' : 'out');

		if (zoomVal !=0) {
			if (!zapTimer) {
				zapTimer = window.setTimeout(zoomAndPanContinuousStep, zapStepDuration);
			}
		} else {
			zoomAndPanContinuousStop();
			self.updateView();
		}
	}

	this.pan =  function (panDir) {
		// Avoid redundant calls resulting in redundant updateView calls below.
		if (panDir == 'horizontalStop' && Z.panningX == 'stop') { return; }
		if (panDir == 'verticalStop' && Z.panningY == 'stop') { return; }
		
		// Pan direction refers to the pan of the view - the opposite of the movement of the image.
		switch(panDir) {
			case 'left' :
				if (panX <= 0) { panX += panStepDistance; }
				break;
			case 'up' :
				if (panY <= 0) { panY += panStepDistance; }
				break;
			case 'down' :
				if (panY >= 0) { panY -= panStepDistance; }
				break;
			case 'right' :
				if (panX >= 0) { panX -= panStepDistance; }
				break;
			case 'horizontalStop' :
				panX = 0;
				break;
			case 'verticalStop' :
				panY = 0;
				break;
			case 'stop' :
				panX = 0;
				panY = 0;
				break;
		}
		Z.panningX = (panX == 0) ? 'stop' : ((panX > 0) ? 'left' : 'right');
		Z.panningY = (panY == 0) ? 'stop' : ((panY > 0) ? 'up' : 'down');
		zapTierCurrentZoomUnscaledX = Z.imageX * convertTierScaleToZoom(tierCurrent, 1);
		zapTierCurrentZoomUnscaledY = Z.imageY * convertTierScaleToZoom(tierCurrent, 1);

		if (panX !=0 || panY != 0) {
			if (!zapTimer) {
				zapTimer = window.setTimeout(zoomAndPanContinuousStep, zapStepDuration);
			}
		} else {
			zoomAndPanContinuousStop();
			self.updateView();
		}
	}

	function zoomAndPanContinuousStep () {
		if (zapTimer) {
			// If interval, pan, zoom values not cleared, pan and/or zoom one step.
			if (panX != 0 || panY != 0 || zoomVal != 0) {
				zoomAndPan(panX, panY, zoomVal);
				// If pan and zoom variables have not been cleared, recall timer.
				zapTimer = window.setTimeout(zoomAndPanContinuousStep, zapStepDuration);
			}
		}
	}

	function zoomAndPan (stepX, stepY, stepZ) {
		// Pan constraint is applied separately to direct pan and to the indirect pan that
		// occurs when zooming out if image off-center. This enables prevention rather
		// than correction of dissallowed pan and avoids jitter at boundary conditions.
		var viewPanned = false, syncSlider = false, syncNav = false;
		var constrainedZ = self.getZoom();

		if (stepZ != 0) {
			// Calculate change to scale of tier.  For zoom buttons and keys, meter progress by
			// increasing weight of each step as tier scale grows and decreasing as scale shrinks.
			var targetScale = tierScale *  (1 + stepZ);

			// Calculate target zoom for current step based on target scale for current step.
			var targetZoom = convertTierScaleToZoom(tierCurrent, targetScale);

			// Constrain target zoom.
			constrainedZ = constrainZoom(targetZoom);
			if (constrainedZ != Z.imageZ) {
				// Scale the viewport display to implement zoom step.
				syncSlider = syncNav = scaleTierToZoom(constrainedZ);
			}
		}

		if (stepX != 0 || stepY != 0) {
			// Calculate new container position.
			var targetL = parseFloat(cS.left) + stepX;
			var targetT = parseFloat(cS.top) + stepY;

			// Calculate constrained new position and set viewport display to new position.
			var constrainedPt = constrainPan(targetL, targetT, constrainedZ, Z.imageR, 'container');
			
			// DEV NOTE: Rounding addresses Firefox bug that causes assignment of zero value to fail when scrolling up from
			// bottom and value of cS.top to stop incrementing at -50 rather than increasing to appropriate positive constraint.
			cS.left = Math.round(constrainedPt.x) + 'px';
			cS.top = Math.round(constrainedPt.y) + 'px';

			viewPanned = true;
			syncNav = true;		
					
			var deltaX = constrainedPt.x - displayL;
			var deltaY = constrainedPt.y - displayT;
			if (oD && tierBackfillDynamic && (Z.mobileDevice || (Math.abs(deltaX) > (viewW / 2) || Math.abs(deltaY) > (viewH / 2)))) {
				redisplayCachedTiles(oD, tierBackfillOversize, tilesBackfillCached, 'simple', false, 'Updating backfill oversize display');
			}
		}

		// Sync toolbar slider, and navigator every other step if visible and update required.
		if (zapStepCount % 2 == 0) { self.syncViewportRelated(); }
		zapStepCount++;

		// Load new tiles as needed during panning (not zooming).
		/* DEV NOTE: Updating tiles while panning disabled. Requires optimization.
		if (viewPanned) {
			var canvasScale = (Z.useCanvas) ? (parseFloat(vS.width) / vD.width) : 1;
			var maxDim = Math.max(TILE_WIDTH, TILE_HEIGHT);
			var loadThreshold = Math.round(maxDim / panStepDistance * tierScale * canvasScale);
			var loadStep = (zapStepCount % loadThreshold == 0 && zapStepCount != 0);
			if (loadStep) { updateViewWhilePanning(stepX, stepY); }
		}*/
	}

	// Transition smoothly to new view. Image coordinates input, converted to viewport coordinates,
	// then zoom and pan, then updateView to convert changes back to image coordinates.
	this.zoomAndPanToView = function (targetX, targetY, targetZ, targetR, duration, steps, callback) {
		
		//First stop any zoom or pan in progress.
		self.zoomAndPanAllStop();
		
		// Second, if block enabled to prevent conflict with hotspot click-link, do not implement new zoom-and-pan effect and clear block.
		if (Z.clickZoomAndPanBlock) { 
			Z.clickZoomAndPanBlock = false;
			return; 
		}
		
		// Optional parameters override defaults, if set.
		if (typeof targetX === 'undefined' || targetX === null) { targetX = Z.imageX; }
		if (typeof targetY === 'undefined' || targetY === null) { targetY = Z.imageY; }
		if (typeof targetZ === 'undefined' || targetZ === null) { targetZ = Z.imageZ; }
		if (typeof targetR === 'undefined' || targetR === null) { targetR = Z.imageR; }
		if (typeof duration === 'undefined' || duration === null) { duration = zaptvDuration; }
		if (typeof steps === 'undefined' || steps === null) { steps = zaptvSteps; }

		// Calculate special values.
		if (targetX == 'center' || isNaN(parseFloat(targetX))) { targetX = Z.imageCenterX; }
		if (targetY == 'center' || isNaN(parseFloat(targetY))) { targetY = Z.imageCenterY; }
		if (targetZ == -1 || isNaN(parseFloat(targetZ))) { targetY = Z.fitZ; }

		// If X or Y values are null, assign initial value (typically center point).
		if (typeof targetX === 'undefined' || targetX === null) { targetX = Z.initialX; }
		if (typeof targetY === 'undefined' || targetY === null) { targetY = Z.initialY; }
		if (typeof targetR === 'undefined' || targetR === null) { targetR = Z.imageR; } // Note: current R not initial R. Permits standard use without R parameter.

		// Validate zoom value and convert to 0.01 to 1 range if in 1 to 100 range.
		if (typeof targetZ === 'undefined' || targetZ === null) {
			targetZ = Z.initialZ;
		} else if (targetZ > 1 && targetZ < 2 && targetZ % 1 != 0) {
			targetZ = 1;
		} else if (targetZ > 1) {
			targetZ /= 100;
		} else if (targetZ > 0.99 && targetZ < 1 && ((targetZ * 100) % 1) != 0) {
			targetZ = 1;
		}

		// Constrain target coordinates.
		var constrainedTargetPoint = constrainPan(targetX, targetY, targetZ, targetR, 'image');
		targetX = constrainedTargetPoint.x;
		targetY = constrainedTargetPoint.y;
		targetZ = constrainZoom(targetZ);
		
		// Implement zoom and pan to view, if pan is needed or zoom is needed and it is not outside min and max constrains.
		if (Math.round(targetX) != Math.round(Z.imageX) || Math.round(targetY) != Math.round(Z.imageY) || Math.round(targetZ * 100000) != Math.round(Z.imageZ * 100000) || Math.round(targetR) != Math.round(Z.imageR)) {
			// Disable interactivity if steps include rotation to avoid stopping between 90 degree increments.
			Z.interactivityOff = true;

			// Set step counter.
			zaptvStepCurrent = 0;

			// Begin steps toward target coordinates.
			zoomAndPanToViewStep(targetX, targetY, targetZ, targetR, duration, steps, callback);
		}
	}

	function zoomAndPanToViewStep (tX, tY, tZ, tR, duration, steps, callback) {
		// Increment step counter and calculate time values.
		zaptvStepCurrent++;
		var stepDuration = duration / steps;
		var currentStepTime = zaptvStepCurrent * stepDuration;

		// Calculate eased step values.
		var newX = Z.Utils.easing(Z.imageX, tX, currentStepTime, duration);
		var newY = Z.Utils.easing(Z.imageY, tY, currentStepTime, duration);
		var newZ = Z.Utils.easing(Z.imageZ, tZ, currentStepTime, duration);
		var newR = Z.Utils.easing(Z.imageR, tR, currentStepTime, duration);
				
		// DEV NOTE: Additional option: adjust pan for zoom. When zooming in, all points move
		// away from center which magnifies pan toward points to right and/or below center and
		// minifies pan toward points to left and above center. Zooming out creates opposite
		// effect. Current implementation mitigates this impact partially and adequately.

		// Convert step image pixel values to viewport values.
		var newPt = convertImageCoordsToViewportEdgeCoords(newX, newY, newZ);
		var newL = newPt.x;
		var newT = newPt.y;
		
		// Apply new x, y, z, r values and set components to sync.
		var syncSlider = false, syncNav = syncOversize = false;
		if (parseFloat(cS.left) != newL || parseFloat(cS.top) != newT) {
			cS.left = newL + 'px';
			cS.top = newT + 'px';
			syncNav = true;
			if (oD && tierBackfillDynamic) {
				syncOversize = true;
			}
		}
		if (newZ != Z.imageZ) {
			scaleTierToZoom(newZ, false);
			syncSlider = syncNav = true;
			if (oD && tierBackfillDynamic) {
				oCtx.restore();
				oCtx.save();
				oCtx.scale(tierBackfillOversizeScale, tierBackfillOversizeScale);
				syncOversize = true;
			}
		}
		if (newR != Z.imageR) {
			Z.Utils.rotateElement(cS, newR);
			if (oD && tierBackfillDynamic) {
				var deltaR = newR - Z.imageR;
				oCtx.rotate(deltaR * Math.PI / 180);
				syncOversize = true;
			}
			Z.imageR = newR;
			syncNav = true;
		}

		// Redraw oversizeDisplay if sync required. Pan, zoom, and rotation set above.
		if (syncOversize) {
			redisplayCachedTiles(oD, tierBackfillOversize, tilesBackfillCached, 'simple', false, 'Updating backfill oversize display');
		}
		
		// Sync overlays every step if visible to ensure smoothly synchronized scaling. Sync toolbar slider and navigator every other step if visible and update required.
		if (zaptvStepCurrent % 2 == 0) {
			self.syncViewportRelated(false, false, syncSlider, syncNav, syncSlider);
		}
		
		var blockSteps = (Z.tour && Z.tourStop && Math.round(Z.imageR % 90) == 0)

		// Take additional step toward target or finalize view, depending on step counter.
		if (zaptvStepCurrent < steps+1 && !blockSteps) {
			zaptvTimer = window.setTimeout( function () { zoomAndPanToViewStep(tX, tY, tZ, tR, duration, steps, callback); }, stepDuration);
		
		} else {
			Z.interactivityOff = false;
			zoomAndPanToViewStop();
			self.updateView();	
			if (typeof callback === 'function') { callback(); }
		}
	}

	this.zoomAndPanAllStop =  function (override, overridePlaying) {		
		if (!Z.interactivityOff) {
			if (zaptvTimer) { 
				zoomAndPanToViewStop();
			}
			if (Z.tourPlaying && overridePlaying) { 
				self.tourStop();
				override = false;
			}
			if (Z.slideshowPlaying && overridePlaying) {
				self.slideshowStop();
				override = false;
			}
			if (Z.smoothPan && smoothPanInterval !== null) {
				if(!Z.mouseIsDown) { smoothPanStop(true); }
				override = true;
			}
			if (!override) { self.updateView(); }
		}
	}

	function zoomAndPanContinuousStop () {
		panX = 0;
		panY = 0;
		zoomVal = 0;
		zapStepCount = 0;
		if (zapTimer) {
			window.clearTimeout(zapTimer);
			zapTimer = null;
		}
	}

	function zoomAndPanToViewStop () {
		// Call when completing zoomAndPanToView steps, when interrupting them, and when
		// beginning user interaction that would conflict with continued zoom and pan steps.
		if (zaptvTimer) {
			window.clearTimeout(zaptvTimer);
			zaptvTimer = null;
		}
	}
	
	// Sync related displays and components.
	this.syncViewportRelated = function (syncWatermarks, syncHotspots, syncSlider, syncNav, syncRuler) {
		if (typeof syncSlider == 'undefined' || syncSlider) { syncToolbarSliderToViewport(); }
		if (typeof syncNav == 'undefined' || syncNav)  { syncNavigatorToViewport(); }
	}

	this.scaleTierToZoom = function (imageZ, syncOversize) {
		var sync = scaleTierToZoom(imageZ, syncOversize);
		if (sync) { self.syncViewportRelated(); }
	}

	function scaleTierToZoom (imageZ, syncOversize) {
		// Main function implementing zoom through current tier scaling.  Used by zoomAndPan
		// function of zoom buttons and keys, sliderSlide and sliderSnap functions of slider, and
		// zoomAndPanToView function of Reset key and mouse-click and alt-click zoom features.
		// Note that it uses CSS scaling in canvas contexts and image element scaling otherwise.

		// Track whether function has scaled values so other components will be updated.
		var sync = false;

		// Calculate target tier scale from zoom input value.
		var targetTierScale = convertZoomToTierScale(tierCurrent, imageZ);

		// If input zoom requires a change in scale, continue.
		if (targetTierScale != tierScale) {

			// Update tracking variables.
			tierScale = targetTierScale;

			// Calculate scale adjusting for current scale previously applied to canvas or tiles.
			var scaleDelta = targetTierScale / tierScalePrior;

			// Calculate new size and position - X and Y from panning are applied when drawing tiles or, for backfill, below.
			var newW = displayW * scaleDelta;
			var newH = displayH * scaleDelta;
			var newL = (displayW - newW) / 2;
			var newT = (displayH - newH) / 2;

			// Constrain pan during zoom-out.
			if (targetTierScale < tierScalePrior) {
				var constrainedPt = constrainPan(parseFloat(cS.left), parseFloat(cS.top), imageZ, Z.imageR, 'container');
				cS.left = constrainedPt.x + 'px';
				cS.top = constrainedPt.y + 'px';
			}

			// Apply new scale to displays.
			if (Z.useCanvas) {				
				// Redraw viewport display using CSS scaling.
				vS.width = newW + 'px';
				vS.height = newH + 'px';
				vS.left = newL + 'px';
				vS.top = newT + 'px';

				// Sync backfill display and oversize backfill display, if present. Backfill display assigned different size and position because backfill is sized 
				// to content not viewport, to support Navigator panning. Dynamic backfill used where image size prevent caching of a tier of sufficient quality
				// (three tiers less than current tier).  Oversize display used whenever dynamic backfill is used, to provide fast backfill for rapid zoom or pan 
				// using tiles from always precached third tier. Oversize implementation conditional on scale threshold of 10,000 pixels width or height, through
				// actual scaling limit of browser are approximately 10,000, 100,000, and 1M for Chrome, Firefox, and IE/Safari respectively.
				tierBackfillOversizeScale = convertZoomToTierScale(tierBackfillOversize, self.getZoom());
				var override = (tierBackfillOversizeScale > 8); // Slider snap or mousewheel can create need for oversize backfill before selectTier resets tierBackfillDynamic = true.
				if (tierBackfillDynamic || override) {
			
					// Update oversize backfill if conditions apply. Variable syncOversize avoids duplicate redisplays of oversize backfill. Set false by calls from zoomAndPan,
					// zoomAndPanToViewStep (and indirectly, Reset), and set true or unset by sliderSnap, sliderSlide, and handlers for mousewheel, and gestures.
					if (oCtx !== null && typeof syncOversize === 'undefined' || syncOversize === null || syncOversize && oD && (Z.zooming != 'in' || (newW > Z.scaleThreshold || newH > Z.scaleThreshold))) {
						oCtx.restore();
						oCtx.save();
						oCtx.scale(tierBackfillOversizeScale, tierBackfillOversizeScale);
						oCtx.rotate(Z.imageR * Math.PI / 180);
						redisplayCachedTiles(oD, tierBackfillOversize, tilesBackfillCached, 'simple', false, 'Updating backfill oversize display');
					}
			
					var targetBackfillTierScale = convertZoomToTierScale(tierBackfill, imageZ);
					tierBackfillScale = targetBackfillTierScale;
					var scaleBackfillDelta = targetBackfillTierScale / tierBackfillScalePrior;
					var newBackfillW = backfillW * scaleBackfillDelta;
					var newBackfillH = backfillH * scaleBackfillDelta;					
					var newBackfillL = backfillL + ((backfillW - newBackfillW) / 2);
					var newBackfillT = backfillT + ((backfillH - newBackfillH) / 2);					
					bS.width = newBackfillW + 'px';
					bS.height = newBackfillH + 'px';
					bS.left = newBackfillL + 'px';
					bS.top = newBackfillT + 'px';
					
				} else {
					if (oD) { Z.Utils.clearDisplay(oD); } // If use slider to zoom-in then zoom-out without stopping to update view, must clear oversize backfill, if present, or it will show in borders.
				
					newW = backfillW * scaleDelta;
					newH = backfillH * scaleDelta;
					newL = backfillL + ((Z.imageX  * (1 - scaleDelta)) * Z.imageZ);
					newT = backfillT + ((Z.imageY * (1 - scaleDelta)) * Z.imageZ);
					bS.width = newW + 'px';
					bS.height = newH + 'px';
					bS.left = newL + 'px';
					bS.top = newT + 'px';
				}
				
			} else {
				// In non-canvas context, scaling of each tile image is required.
				redisplayCachedTiles(vD, tierCurrent, tilesCached, 'centerOut', false, 'Scaling: non-canvas zoom');

				if (tierBackfillDynamic) {
					var buffer = BACKFILL_BUFFER;
					backfillW = displayW * buffer;
					backfillH = displayH * buffer;
					backfillL = -(displayW / buffer);
					backfillT = -(displayH / buffer);
					backfillCtrX = displayCtrX * buffer;
					backfillCtrY = displayCtrY * buffer;
					bD.width = backfillW;
					bD.height = backfillH;		
					bS.width = bD.width + 'px';
					bS.height = bD.height + 'px';
					bS.left = backfillL + 'px';
					bS.top = backfillT + 'px';
				} else {
					var tierBackfillW = tierWs[tierBackfill];
					var tierBackfillH = tierHs[tierBackfill];
					bD.width = tierBackfillW;
					bD.height = tierBackfillH;
					var deltaX = Z.imageX * imageZ;
					var deltaY = Z.imageY * imageZ;
					backfillL = (displayCtrX - deltaX);
					backfillT = (displayCtrY - deltaY);
					bS.left = backfillL + 'px';
					bS.top = backfillT + 'px';
				}

				// And scaling of each tile is also required for backfill display.
				redisplayCachedTiles(bD, tierBackfill, tilesBackfillCached, 'simple', false, 'Scaling: non-canvas zoom - backfill');
			}
			sync = true;
		}
		return sync;
	}

	this.reset = function (prior) {
		if (!prior) {
			self.zoomAndPanToView(Z.initialX, Z.initialY, Z.initialZ, Z.initialR);
		} else {
			self.zoomAndPanToView(Z.priorX, Z.priorY, Z.priorZ, Z.priorR);
		}
		recordPriorViewCoordinates(true);
	}


	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
	//::::::::::::::::::::::::::::::::::: FULL VIEW FUNCTIONS :::::::::::::::::::::::::::::::::::::
	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::

	this.toggleFullViewModeExternal = function () {
		// Assumes call from external toolbar and internal toolbar hidden. Sets tracking variable to cause display
		// Exit button over viewport in full screen mode when external toolbar is hidden under viewport.
		buttonFullViewExitExternalVisible = true;
		self.toggleFullViewMode();
	}
	
	this.toggleFullViewMode =  function (override, escaped) {
		// DEV NOTE: Testing interaction between mode change and zoom-and-pan in progress.
		//self.zoomAndPanAllStop();
		if (Z.maskingSelection && Z.maskClearOnUserAction) { self.clearMask(); }
		
		var width = null;
		var height = null;

		// If override is false (called by Escape key) set false, otherwise, set to opposite of current state.
		Z.fullView = (typeof override !== 'undefined' && override !== null) ? override : !Z.fullView;
		
		// Declare and set document references.
		var fvB = document.body;
		var fvbS = fvB.style;
		var fvdS = document.documentElement.style;
		var fvvS = Z.ViewerDisplay.style;
		var fvcS = Z.Utils.getElementStyle(Z.pageContainer);
		var dimensions;			

		if (Z.fullView) {
			// Record non-full-page values.
			fvBodW = fvbS.width;
			fvBodH = fvbS.height;			
			fvBodO = fvbS.overflow;
			fvDocO = fvdS.overflow;
			fvContBC = (Z.Utils.stringValidate(fvcS.backgroundColor) && fvcS.backgroundColor != 'transparent') ? fvcS.backgroundColor : (Z.Utils.stringValidate(fvbS.backgroundColor) && fvbS.backgroundColor != 'transparent') ? fvbS.backgroundColor : Z.Utils.getResource('DEFAULT_FULLVIEWBACKCOLOR');
			fvContPos = fvvS.position;
			fvContIdx = fvvS.zIndex;

			// Implement full screen or full page view.
			if (Z.fullScreenSupported && !Z.fullPageVisible) {
				fullScreenEntering = true;
				Z.Utils.fullScreenView(Z.ViewerDisplay, true);
				dimensions = Z.Utils.getScreenSize();
			} else {
				dimensions = Z.Utils.getWindowSize();
				if (!Z.mobileDevice) {
					fvbS.width = '100%';
					fvbS.height = '100%';
				} else {
					fvbS.width = dimensions.x;
					fvbS.height = dimensions.y;
				}
			}
			width = dimensions.x;
			height = dimensions.y;

			// Update related settings.
			fvbS.overflow = 'hidden';
			fvdS.overflow = 'hidden';
			fvvS.backgroundColor = fvContBC;
			fvvS.position = 'fixed';
			fvvS.zIndex = '99999999';

		} else {

			// Reset related settings.
			fvbS.overflow = fvBodO;
			fvdS.overflow = fvDocO;
			fvvS.backgroundColor = fvContBC;
			fvvS.position = 'relative';
			fvvS.zIndex = fvContIdx;

			// Unimplement full screen or full page view.
			if (Z.fullScreenSupported && !Z.fullPageVisible) {
				Z.Utils.fullScreenView(Z.ViewerDisplay, false, escaped);
			}
			
			fvbS.width = fvBodW;
			fvbS.height = fvBodH;
			width = parseFloat(fvcS.width);
			height = parseFloat(fvcS.height);
			if (isNaN(width)) { width = Z.ViewerDisplay.clientWidth; }
			if (isNaN(height)) { height = Z.ViewerDisplay.clientHeight; }
			
			// Hide exit button in case visible due to external full view call.
			buttonFullViewExitExternalVisible = false;
		}
		
		// Update global viewer size values.
		Z.viewerW = width;
		Z.viewerH = height;

		// Update viewport size and position values.
		if (Z.imagePath != "multiple") {
			self.setSizeAndPosition(width, height);
		} else {
			self.setSizeAndPositionMultiple(width, height);		
		}
		
		// Set full view or full view exit button visible based on full view status.
		// If using external toolbar in page, display external exit button over viewport.
		var bFV = document.getElementById('buttonFullView');
		var bFVE = document.getElementById('buttonFullViewExit');
		if (bFV && bFVE) {
			bFV.style.display = (Z.fullView) ? 'none' : 'inline-block';
			bFVE.style.display = (Z.fullView) ? 'inline-block' : 'none';
		}
		showButtonFullViewExitExternal(buttonFullViewExitExternalVisible);

		// Update component size and position values.
		if (Z.ToolbarDisplay && Z.Toolbar.getInitialized()) {
			Z.toolbarCurrentW = (Z.toolbarW == -1) ? width : Z.toolbarW;
			var toolbarTop = (Z.toolbarPosition == 1) ? Z.viewerH - Z.toolbarH : 0;
			Z.Toolbar.setSizeAndPosition(Z.toolbarCurrentW, null, null, toolbarTop);
		}
		if (Z.NavigatorDisplay && Z.Navigator.getInitialized()) { Z.Navigator.setSizeAndPosition(Z.navigatorW, Z.navigatorH, Z.navigatorL, Z.navigatorT); }
		if (Z.RulerDisplay && Z.Ruler.getInitialized()) { Z.Ruler.setSizeAndPosition(null, null, null, null); }

		// Update viewer min and max defaults for resized viewport. Note that zoom-to-fit will be
		// applied if required when changing to full page mode, but not when returning from it.
		self.validateXYZDefaults();

		// Apply constraints to new view if not disabled by optional parameters.
		Z.imageZ = constrainZoom(Z.imageZ);
		var x = parseFloat(cS.left);
		var y = parseFloat(cS.top);
		var constrainedPt = constrainPan(x, y, Z.imageZ, Z.imageR, 'container');
		cS.left = constrainedPt.x + 'px';
		cS.top = constrainedPt.y + 'px';

		self.updateView(true);
	}

	function showButtonFullViewExitExternal (value) {	
		if (value) {
			if (!buttonFullViewExitExternal) { configureButtonFullViewExitExternal(); }
			buttonFullViewExitExternal.elmt.style.display = 'inline-block';
		} else {
			if (buttonFullViewExitExternal) { buttonFullViewExitExternal.elmt.style.display = 'none'; }
		}
	}

	function configureButtonFullViewExitExternal () {	
		var btnTxt = Z.Utils.getResource('UI_FVCANCELBUTTONTEXT');
		var btnW = 34;
		var btnH = 34;
		var btnMargin = 20;
		var btnL = parseFloat(Z.viewerW) - (btnW + btnMargin);
		var btnT = parseFloat(Z.viewerH) - (btnH + btnMargin);
		var btnColor = Z.Utils.getResource('DEFAULT_FULLVIEWEXITEXTERNALBUTTONCOLOR');
		buttonFullViewExitExternal = new Z.Utils.Button('buttonFullViewExitExternal', btnTxt, null, null, null, null, btnW + 'px', btnH + 'px', btnL + 'px', btnT + 'px', 'mousedown', buttonFullViewExitExternalHandler, 'TIP_TOGGLEFULLVIEWEXITEXTERNAL', 'solid', '1px', btnColor, '0px', '0px');
		Z.ViewerDisplay.appendChild(buttonFullViewExitExternal.elmt);
	}

	function buttonFullViewExitExternalHandler () {
		self.toggleFullViewMode(false);
	}



	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
	//::::::::::::::::::::::::::::::::::::: EVENT FUNCTIONS ::::::::::::::::::::::::::::::::::::
	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::

	// Handle mouse and touch events that are Viewport-specific. Keyboard events are handled 
	// at the level of the Viewer. Disable right-click / control-click / click-hold menu.
	function initializeViewportEventListeners () {
		Z.Utils.addEventListener(cD, 'mousedown', viewportEventsHandler);
		Z.Utils.addEventListener(cD, 'mousemove', Z.Utils.preventDefault);
		Z.Utils.addEventListener(cD, 'touchstart', viewportEventsHandler);
		Z.Utils.addEventListener(cD, 'touchmove', viewportEventsHandler);
		Z.Utils.addEventListener(cD, 'touchend', viewportEventsHandler);
		Z.Utils.addEventListener(cD, 'touchcancel', viewportEventsHandler);
		Z.Utils.addEventListener(cD, 'gesturestart', viewportEventsHandler);
		Z.Utils.addEventListener(cD, 'gesturechange', viewportEventsHandler);
		Z.Utils.addEventListener(cD, 'gestureend', viewportEventsHandler);
		Z.Utils.addEventListener(bD, 'contextmenu', Z.Utils.preventDefault);
		Z.Utils.addEventListener(vD, 'contextmenu', Z.Utils.preventDefault);
	}
	
	function viewportEventsHandler (event) {		
		var event = Z.Utils.event(event);
		var eventType = event.type;			
		if (event && eventType) {
		
			// Debug option: use next line to verify touch events properly preventing default simulation of mouse events.
			//if (eventType == 'mouseover' || eventType == 'mousedown' || eventType == 'mouseup' || eventType == 'mouseout') { alert('mouse event: ' + eventType); }
			
			// Prevent unwanted effects: interactivity or mouse-panning if parameters specify, zoom on right-click,
			// page dragging in touch contexts, and conflicting zoom-and-pan function calls. 
			var openPoly = false;
			var isRightMouseBtn = Z.Utils.isRightMouseButton(event);
			var isAltKey = event.altKey;
			var blockRightClick = isRightMouseBtn && !openPoly;
			
			if (eventType == 'mousedown' || eventType == 'touchstart' || (Z.tourPlaying && Z.tourStop)) { 
				self.zoomAndPanAllStop();
				Z.interactivityOff = false;
			}
			
			if (Z.touchSupport && !Z.clickZoomAndPanBlock && eventType != 'touchmove' && eventType != 'gesturechange') { 
				event.preventDefault(); 
			}
			if (eventType == 'mousedown') {
				var displayMouseDownTimer = window.setTimeout( function () { self.zoomAndPanAllStop(false, true); }, 1);
				if (Z.maskingSelection && Z.maskClearOnUserAction) { self.clearMask(); }
			} else if (eventType == 'touchstart' || eventType == 'gesturestart') {
				event.preventDefault(); // Prevent delay and simulated mouse events.
				self.zoomAndPanAllStop(false, true);
				if (Z.maskingSelection && Z.maskClearOnUserAction) { self.clearMask(); }
			}
		
			// Handle event resetting.
			switch(eventType) {
				case 'mouseover' :
					// Prevent page scrolling using arrow keys. Also implemented in text element blur handler.
					if (!Z.fullView && document.activeElement.tagName != 'TEXTAREA') {
						Z.Viewer.initializeViewerKeyDefaultListeners(true);
					}
					break;					
				case 'mousedown' :
					// Ensure mouse interaction with viewport re-enables key interaction by removing focus from any text area and adding key listeners.
					if (!Z.fullView && document.activeElement) { document.activeElement.blur(); }
					Z.Viewer.initializeViewerKeyEventListeners(true);			
					
					// Note: handler for mouse down event attached to viewport, mouse up attached to viewer.
					Z.Utils.addEventListener(document, 'mousemove', viewportEventsHandler);
					Z.Utils.addEventListener(document, 'mouseup', viewportEventsHandler);
					break;					
				case 'mouseup' :
					Z.Utils.removeEventListener(document, 'mousemove', viewportEventsHandler);
					Z.Utils.removeEventListener(document, 'mouseup', viewportEventsHandler);
					break;
			}

			// Handle event actions.
			viewportEventsManager(event);
			
			if (eventType == 'mousedown' || eventType == 'mousemove') { return false; }
		}	
	}
	
	function viewportEventsManager (event) {
		var vpIDStr = viewportID.toString();
		
		var event = Z.Utils.event(event);
		var eventType = event.type;
		if (event && eventType) {
			
			var touch, target, relatedTarget, mPt;
			if (eventType == 'touchstart' || eventType == 'touchmove' || eventType == 'touchend' || eventType == 'touchcancel') {
				touch = Z.Utils.getFirstTouch(event);
				if (typeof touch !== 'undefined') {
					target = touch.target;
					mPt = new Z.Utils.Point(touch.pageX, touch.pageY);
				}
			} else {
				target = Z.Utils.target(event);
				relatedTarget = Z.Utils.relatedTarget(event);
				var isRightMouseBtn = Z.Utils.isRightMouseButton(event);
				var isAltKey = event.altKey;
				mPt = Z.Utils.getMousePosition(event);
				if (Z.smoothPan) { smoothPanMousePt = mPt; }
			}
					
			// Standardize Firefox mouse wheel event.
			if (eventType == 'DOMMouseScroll') { eventType = 'mousewheel'; }
			
			// Calculate zoom and click values.
			var zVal = self.getZoom();	
			var zValStr = (zVal * 100).toString();
			var clickPt;
			if (typeof mPt !== 'undefined' && mPt !== null) {
				clickPt = self.getClickCoordsInImage(event, zVal, mPt);
			}
					
			// Implement actions.
			switch(eventType) {
					
				case 'mousedown' :
					Z.mouseIsDown = true;
					dragPtStart = new Z.Utils.Point(mPt.x, mPt.y); // Variables for dragging set and cleared separately from mouse position variables.
					cD.mouseXPrior = mPt.x;
					cD.mouseYPrior = mPt.y;
						
					Z.Utils.hideMessage(); // Hide any tip if first use to avoid need for clicking OK button.
					
					if (Z.smoothPan && !isAltKey && Z.mousePan) {
						smoothPanStart();
					}					
					break;
					
				case 'mousemove' :
					dragPtCurrent = new Z.Utils.Point(mPt.x, mPt.y);
					var mPtZX = (clickPt.x - Z.imageX) * zVal;
					var mPtZY = (clickPt.y - Z.imageY) * zVal;
					
					// Clear double-click timer if no need to close polygon.
					if (clickTimer) {
						clearTimeout(clickTimer);
						clickTimer = null;
					}
					
					if (!isAltKey && Z.mousePan) {
							
						// Pan the image.
						if (smoothPanInterval) {
							// In smooth pan mode. Pan occurs in interval handler. Get mouse position.
							smoothPanMousePt = mPt;
							
						} else {
							// In direct pan mode. Calculate change in mouse position.
							var deltaX = mPt.x - cD.mouseXPrior;
							var deltaY = mPt.y - cD.mouseYPrior;

							if (!isNaN(deltaX) && !isNaN(deltaY)) {
								// Calculate new position of displays container.
								var newL = parseFloat(cS.left) + deltaX;
								var newT = parseFloat(cS.top) + deltaY;

								// Constrain new position.
								var constrainedPt = constrainPan(newL, newT, Z.imageZ, Z.imageR, 'container');
								cS.left = constrainedPt.x + 'px';
								cS.top = constrainedPt.y + 'px';

								// Update stored page coordinates for next call to this function.
								cD.mouseXPrior = mPt.x;
								cD.mouseYPrior = mPt.y;

								// Implement oversize backfill if required.
								var deltaX = constrainedPt.x - displayL;
								var deltaY = constrainedPt.y - displayT;
								if (oD && tierBackfillDynamic && (Z.mobileDevice || (Math.abs(deltaX) > (viewW / 2) || Math.abs(deltaY) > (viewH / 2)))) {
									redisplayCachedTiles(oD, tierBackfillOversize, tilesBackfillCached, 'simple', false, 'Updating backfill oversize display');
								}
								
								// Sync navigator rectangle if visible.
								if (Z.Navigator) {
									var currentCenterPt = self.calculateCurrentCenterCoordinates(constrainedPt, Z.imageZ, Z.imageR);
									Z.Navigator.syncNavigatorRectangleToViewport(currentCenterPt);
								}
							}
						}
					}
					break;
					
				case 'mouseup' :					
					Z.mouseIsDown = false;
					document.mousemove = null;
					document.mouseup = null;
					var dragPtEnd;
					
					if (!Z.mouseOutDownPoint) {
						dragPtEnd = new Z.Utils.Point(mPt.x, mPt.y);
					} else {
						dragPtEnd = Z.mouseOutDownPoint;
						clickPt = self.getClickCoordsInImage(event, zVal, Z.mouseOutDownPoint);
					}
					
					var dragDist = Z.Utils.calculatePointsDistance(dragPtStart.x, dragPtStart.y, dragPtEnd.x, dragPtEnd.y);
					if (dragDist < 4) {
			
						if (Z.clickZoom) {
							var doubleClick = (clickTimer && Z.doubleClickZoom) ? true : false;
							var clickPtZoom = self.getClickZoomCoords3D(event, dragPtStart, tierCurrent, tierScale, doubleClick);

							if (!Z.doubleClickZoom) {
								// DEV NOTE: Timeout in line below is placeholder workaround for caption anchor failure in Firefox necessary if not implementing single-click delay below.
								var viewerDisplayMouseUpClickZoomTimer = window.setTimeout( function () { self.zoomAndPanToView(clickPtZoom.x, clickPtZoom.y, clickPtZoom.z); }, 1);

							} else {
								if (!clickTimer) { // First click, delay and wait for second click.
									clickTimer = setTimeout(function(event) {
										clickTimer = null;
										self.zoomAndPanToView(clickPtZoom.x, clickPtZoom.y, clickPtZoom.z);										
									}, Z.doubleClickDelay);																			

								} else { // Second click.
									clearTimeout(clickTimer);
									clickTimer = null;
									self.zoomAndPanToView(clickPtZoom.x, clickPtZoom.y, clickPtZoom.z);
								}
							}

						} else if (Z.clickPan) {
							self.zoomAndPanToView(clickPtZoom.x, clickPtZoom.y, Z.imageZ);
						}

					} else {
						dragPtCurrent = null;

						// Test for need for updateView. If in smoothPanGliding this test occurs before smooth pan interval sees that mouse is up.
						if (Z.mousePan && !Z.smoothPan) { self.updateView(); }
					}

					// If mouse-dragged out of viewer display rather than mousing out, hide components.
					if (Z.mouseOutDownPoint) {
						if (Z.ToolbarDisplay && Z.toolbarAutoShowHide) { Z.Toolbar.show(false); }
						if (Z.NavigatorDisplay && Z.navigatorVisible > 1) { Z.Navigator.setVisibility(false); }
					}
					break;
					
				case 'touchstart' :
					if (touch && !gestureInterval) {					
						Z.mouseIsDown = true;
						wasGesturing = false;
						dragPtStart = new Z.Utils.Point(mPt.x, mPt.y);
						cD.mouseXPrior = mPt.x;
						cD.mouseYPrior = mPt.y;

						Z.Utils.hideMessage(); // Hide any tip if first use to avoid need for clicking OK button.
														
						if (Z.smoothPan && !isAltKey  && Z.mousePan) {
							// DEV NOTE: smooth pan disabled for touch events in current implementation because touch interfaces introduce smooth interaction due to response delays. 	
							//smoothPanStart();
						}						
					}
					break;
					
				case 'touchmove' :					
					// Touches are prevented when gesturing, as well as when in process of ending gesture
					// by lifting fingers - even when fingers are lifted separately. No bungee drawing between 
					// touches to create control points as no tracking of finger when not touching.
					if (touch && !gestureInterval && !wasGesturing) {	
					
						dragPtCurrent = new Z.Utils.Point(mPt.x, mPt.y);
						var mPtZX = (clickPt.x - Z.imageX) * zVal;
						var mPtZY = (clickPt.y - Z.imageY) * zVal;
					
						// Clear double-click timer if no need to close polygon.
						if (clickTimer) {
							clearTimeout(clickTimer);
							clickTimer = null;
						}

						if (!isAltKey && Z.mousePan) { 
						
							// Pan the image. DEV NOTE: smooth pan disabled for touch events in current implementation because touch interfaces introduce smooth interaction due to response delays. 	
							if (smoothPanInterval) { 
								// In smooth pan mode. Pan occurs in interval handler. Get mouse position.
								smoothPanMousePt = mPt;
														
							} else {
								// In direct pan mode. Calculate change in mouse position.
								var deltaX = mPt.x - cD.mouseXPrior;
								var deltaY = mPt.y - cD.mouseYPrior;

								if (!isNaN(deltaX) && !isNaN(deltaY)) {
									// Calculate new position of displays container.
									var newL = parseFloat(cS.left) + deltaX;
									var newT = parseFloat(cS.top) + deltaY;

									// Constrain new position.
									var constrainedPt = constrainPan(newL, newT, Z.imageZ, Z.imageR, 'container');
									cS.left = constrainedPt.x + 'px';
									cS.top = constrainedPt.y + 'px';

									// Update stored page coordinates for next call to this function.
									cD.mouseXPrior = mPt.x;
									cD.mouseYPrior = mPt.y;

									// Implement oversize backfill if required.
									var deltaX = constrainedPt.x - displayL;
									var deltaY = constrainedPt.y - displayT;
									if (oD && tierBackfillDynamic && (Z.mobileDevice || (Math.abs(deltaX) > (viewW / 2) || Math.abs(deltaY) > (viewH / 2)))) {
										redisplayCachedTiles(oD, tierBackfillOversize, tilesBackfillCached, 'simple', false, 'Updating backfill oversize display');
									}

									// Sync navigator rectangle if visible.
									if (Z.Navigator) {
										var currentCenterPt = self.calculateCurrentCenterCoordinates(constrainedPt, Z.imageZ, Z.imageR);
										Z.Navigator.syncNavigatorRectangleToViewport(currentCenterPt);
									}
								}
							}
						}
					}
					break;				
					
				case 'touchend' :							
					if (!gestureInterval && !wasGesturing) {
					
						Z.mouseIsDown = false;
						document.mousemove = null;
						document.mouseup = null;
						var dragPtEnd;
						
						// End event returns touches object as undefined. Use last postion from touchmove
						// or if that has not been set use position from touchstart.
						if (!Z.mouseOutDownPoint) {
							if (typeof mPt !== 'undefined' && mPt !== null) {
								dragPtEnd = new Z.Utils.Point(mPt.x, mPt.y);
							} else if (typeof dragPtCurrent !== 'undefined' && dragPtCurrent !== null) {
								dragPtEnd = dragPtCurrent;
							} else {
								dragPtEnd = dragPtStart;
							}
						} else {
							dragPtEnd = Z.mouseOutDownPoint;
							clickPt = self.getClickCoordsInImage(event, zVal, Z.mouseOutDownPoint);
						}

						var dragDist = Z.Utils.calculatePointsDistance(dragPtStart.x, dragPtStart.y, dragPtEnd.x, dragPtEnd.y);
						if (dragDist < 4) {
					
							if (Z.clickZoom) {
								var doubleClick = (clickTimer && Z.doubleClickZoom) ? true : false;
								var clickPtZoom = self.getClickZoomCoords3D(event, dragPtStart, tierCurrent, tierScale, doubleClick);

								if (!Z.doubleClickZoom) {
									// DEV NOTE: Timeout in line below is placeholder workaround for caption anchor failure in Firefox necessary if not implementing single-click delay below.
									var viewerDisplayMouseUpClickZoomTimer = window.setTimeout( function () { self.zoomAndPanToView(clickPtZoom.x, clickPtZoom.y, clickPtZoom.z); }, 1);

								} else {								
									if (!clickTimer) { // First click, delay and wait for second click.
										clickTimer = setTimeout(function(event) {
											clickTimer = null;
											self.zoomAndPanToView(clickPtZoom.x, clickPtZoom.y, clickPtZoom.z);										
										}, Z.doubleClickDelay);																			

									} else { // Second click.
										clearTimeout(clickTimer);
										clickTimer = null;
										self.zoomAndPanToView(clickPtZoom.x, clickPtZoom.y, clickPtZoom.z);
									}
								}

							} else if (Z.clickPan) {
								self.zoomAndPanToView(clickPtZoom.x, clickPtZoom.y, Z.imageZ);
							}

						} else {
							dragPtCurrent = null;
						
							// Test for need for updateView. If in smoothPanGliding this test occurs before smooth pan interval sees that mouse is up.
							if (Z.mousePan && !smoothPanInterval) { self.updateView(); }
						}

						// If mouse-dragged out of viewer display rather than mousing out, hide components.
						if (Z.mouseOutDownPoint) {
							if (Z.ToolbarDisplay && Z.toolbarAutoShowHide) { Z.Toolbar.show(false); }
							if (Z.NavigatorDisplay && Z.navigatorVisible > 1) { Z.Navigator.setVisibility(false); }
						}		
					}

					break;
					
				case 'touchcancel' :
					if (!gestureInterval && !wasGesturing) {
					
						Z.mouseIsDown = false;
						document.mousemove = null;
						document.mouseup = null;
						var dragPtEnd;
						
						// End event returns touches object as undefined. Use last postion from touchmove
						// or if that has not been set use position from touchstart.
						if (!Z.mouseOutDownPoint) {
							if (typeof mPt !== 'undefined' && mPt !== null) {
								dragPtEnd = new Z.Utils.Point(mPt.x, mPt.y);
							} else if (typeof dragPtCurrent !== 'undefined' && dragPtCurrent !== null) {
								dragPtEnd = dragPtCurrent;
							} else {
								dragPtEnd = dragPtStart;
							}
						} else {
							dragPtEnd = Z.mouseOutDownPoint;
							clickPt = self.getClickCoordsInImage(event, zVal, Z.mouseOutDownPoint);
						}

						var dragDist = Z.Utils.calculatePointsDistance(dragPtStart.x, dragPtStart.y, dragPtEnd.x, dragPtEnd.y);
						if (dragDist < 4) {
					
							if (Z.clickZoom) {
								var doubleClick = (clickTimer && Z.doubleClickZoom) ? true : false;
								var clickPtZoom = self.getClickZoomCoords3D(event, dragPtStart, tierCurrent, tierScale, doubleClick);

								if (!Z.doubleClickZoom) {
									// DEV NOTE: Timeout in line below is placeholder workaround for caption anchor failure in Firefox necessary if not implementing single-click delay below.
									var viewerDisplayMouseUpClickZoomTimer = window.setTimeout( function () { self.zoomAndPanToView(clickPtZoom.x, clickPtZoom.y, clickPtZoom.z); }, 1);

								} else {								
									if (!clickTimer) { // First click, delay and wait for second click.
										clickTimer = setTimeout(function(event) {
											clickTimer = null;
											self.zoomAndPanToView(clickPtZoom.x, clickPtZoom.y, clickPtZoom.z);										
										}, Z.doubleClickDelay);																			

									} else { // Second click.
										clearTimeout(clickTimer);
										clickTimer = null;
										self.zoomAndPanToView(clickPtZoom.x, clickPtZoom.y, clickPtZoom.z);
									}
								}

							} else if (Z.clickPan) {
								self.zoomAndPanToView(clickPtZoom.x, clickPtZoom.y, Z.imageZ);
							}

						} else {
							dragPtCurrent = null;
						
							// Test for need for updateView. If in smoothPanGliding this test occurs before smooth pan interval sees that mouse is up.
							if (Z.mousePan && !smoothPanInterval) { self.updateView(); }
						}

						// If mouse-dragged out of viewer display rather than mousing out, hide components.
						if (Z.mouseOutDownPoint) {
							if (Z.ToolbarDisplay && Z.toolbarAutoShowHide) { Z.Toolbar.show(false); }
							if (Z.NavigatorDisplay && Z.navigatorVisible > 1) { Z.Navigator.setVisibility(false); }
						}		
					}

					break;
					
				case 'gesturestart' :
					viewerDisplayGestureChangeHandler(event); // Run once so values are defined at first movement.
					if (!gestureInterval) { gestureInterval = window.setInterval(zoomGesture, GESTURE_TEST_DURATION); }
					break;
					
				case 'gesturechange' :
					gestureIntervalPercent = Math.round(event.scale * 100) / 100;
					break;
					
				case 'gestureend' :
					if (gestureInterval) {
						window.clearInterval(gestureInterval);
						wasGesturing = true;
						gestureInterval = null;
					}
					if (Z.mousePan) { self.updateView(); }
					break;
			}
		}
	}
	
	function smoothPanStart (newPan) {
	 	if (Z.smoothPanEasing > 1) {
	 		// Stop smooth pan interval already in progress, if any.
			smoothPanStop(newPan);
			
			// Get starting cursor and display positions.
			smoothPanStartPt = dragPtStart;			
			if (smoothPanDisplayStartPt === null) { smoothPanDisplayStartPt = new Z.Utils.Point(parseFloat(cS.left), parseFloat(cS.top)); }
			
			// Start smooth pan interval.
			if (smoothPanInterval === null || newPan) { smoothPanInterval = window.setInterval(smoothPanIntervalHandler, 50); }
		}
	}
	
	function smoothPanStop (clearPan) {
		if (smoothPanInterval !== null && clearPan) {
			window.clearInterval(smoothPanInterval);
			smoothPanInterval = null;
		}
		smoothPanGliding = null;
		smoothPanDisplayStartPt = smoothPanGlideX = smoothPanGlideY = null;
		smoothPanDeltaX = smoothPanDeltaY = smoothPanLastDeltaX = smoothPanLastDeltaY = 0;
	}
	
	function smoothPanIntervalHandler (event) {	
		// Implement drag-pan or drag-glide.
		if (Z.mouseIsDown || smoothPanGliding) {
					
			// Calculate offsets of mouse and display. Use float endpoint for target if set because mouse is up.
			var targetX = (smoothPanGliding) ? smoothPanGlideX : smoothPanMousePt.x;
			var targetY = (smoothPanGliding) ? smoothPanGlideY : smoothPanMousePt.y;
			var deltaMouseX = targetX - smoothPanStartPt.x;
			var deltaMouseY = targetY - smoothPanStartPt.y;
			var deltaDisplayX = parseFloat(cS.left) - smoothPanDisplayStartPt.x;
			var deltaDisplayY = parseFloat(cS.top) - smoothPanDisplayStartPt.y;
			
			// Pan the display if mouse offsets do not equal display offsets.
			var smoothPanRequired = ((!isNaN(deltaMouseX) && !isNaN(deltaMouseY) && !isNaN(deltaDisplayX) && !isNaN(deltaDisplayY)) && (deltaMouseX != 0 || deltaMouseY != 0 || deltaDisplayX != 0 || deltaDisplayY != 0));
			if (smoothPanRequired) {
			
				// Calculate new position of displays container.
				var easingMore = (smoothPanGliding) ? Z.smoothPanGlide : 1;
				var easingEndLess = (smoothPanGliding) ? 1 : 100;
				smoothPanDeltaX = Math.round(((deltaMouseX - deltaDisplayX) / (Z.smoothPanEasing * easingMore)) * easingEndLess) / easingEndLess;
				smoothPanDeltaY = Math.round(((deltaMouseY - deltaDisplayY) / (Z.smoothPanEasing * easingMore)) * easingEndLess) / easingEndLess;
				
				// If dragging track deltas, if gliding use last tracked deltas to constrain glide deltas.
				if (Z.mouseIsDown) {
					smoothPanLastDeltaX = smoothPanDeltaX;
					smoothPanLastDeltaY = smoothPanDeltaY;
				} else {
					if (Math.abs(smoothPanDeltaX) > Math.abs(smoothPanLastDeltaX)) { smoothPanDeltaX = smoothPanLastDeltaX; }
					if (Math.abs(smoothPanDeltaY) > Math.abs(smoothPanLastDeltaY)) { smoothPanDeltaY = smoothPanLastDeltaY; }
				}
				
				// Constrain and implement new position and if effect constrained, also apply constraint to delta values.
				var newL = parseFloat(cS.left) + smoothPanDeltaX;
				var newT = parseFloat(cS.top) + smoothPanDeltaY;
				var constrainedPt = constrainPan(newL, newT, Z.imageZ, Z.imageR, 'container');
				cS.left = constrainedPt.x + 'px';
				cS.top = constrainedPt.y + 'px';
				smoothPanDeltaX -= (newL - constrainedPt.x);
				smoothPanDeltaY -= (newT - constrainedPt.y);
				
				// Implement oversize backfill if required.
				var deltaX = constrainedPt.x - displayL;
				var deltaY = constrainedPt.y - displayT;
				if (oD && tierBackfillDynamic && (smoothPanGliding || (Z.mobileDevice || (Math.abs(deltaX) > (viewW / 2) || Math.abs(deltaY) > (viewH / 2))))) {
					redisplayCachedTiles(oD, tierBackfillOversize, tilesBackfillCached, 'simple', false, 'Updating backfill oversize display');
				}
				
				// Set gliding variable false if delta variable reach zero to finish glide and updateView. Complemented by test in viewportEventsManager in mouseup event.
				if (smoothPanGliding && Math.round(smoothPanDeltaX * easingEndLess) / easingEndLess == 0 && Math.round(smoothPanDeltaY * easingEndLess) / easingEndLess == 0) {
					smoothPanGliding = false; 
				}
								
				// Sync navigator rectangle if visible.
				if (Z.Navigator) {
					var currentCenterPt = self.calculateCurrentCenterCoordinates(constrainedPt, Z.imageZ, Z.imageR);
					Z.Navigator.syncNavigatorRectangleToViewport(currentCenterPt);
				}
			}
		
		} else if (!Z.mouseIsDown && smoothPanGliding === null && smoothPanDeltaX != 0 && smoothPanDeltaY != 0) {
			// Calculate and record extended pan endpoint to enable drag-glide.
			var testL = parseFloat(cS.left) + smoothPanLastDeltaX;
			var testT = parseFloat(cS.top) + smoothPanLastDeltaY;
			var constrainedPt = constrainPan(testL, testT, Z.imageZ, Z.imageR, 'container');
			smoothPanLastDeltaX = constrainedPt.x - parseFloat(cS.left);
			smoothPanLastDeltaY = constrainedPt.y - parseFloat(cS.top);
			if (smoothPanLastDeltaX != 0 || smoothPanLastDeltaY != 0) {
				smoothPanGlideX = smoothPanMousePt.x + smoothPanLastDeltaX;
				smoothPanGlideY = smoothPanMousePt.y + smoothPanLastDeltaY;
				smoothPanGliding = true;
			}
									
		} else {
			// Stop mouse pan by clearing interval.
			smoothPanStop(true);
			self.updateView();
		}
	}
	
	function viewerDisplayGestureChangeHandler (event) {
		var event = Z.Utils.event(event);
		event.preventDefault();
		gestureIntervalPercent = Math.round(event.scale * 100) / 100;
	};	

	function zoomGesture (event) {
		var sync = false;
		if (!Z.mousePan) { return; }  // Disallow touch panning if parameter false.
		var gestureZoom = calculateGestureZoom(tierCurrent, tierScalePrior, gestureIntervalPercent);
		var gestureZoomConstrained = constrainZoom(gestureZoom);
		if (gestureZoom != Z.imageZ) { sync = self.scaleTierToZoom(gestureZoomConstrained); }
	}

	function calculateGestureZoom (tier, scale, gesturePercent) {
		var newScale = scale * gesturePercent;
		var gestureZ = convertTierScaleToZoom(tier, newScale);
		return gestureZ;
	}
	
	this.fullScreenEscapeHandler = function (event) {		
		if (fullScreenEntering) { 
			fullScreenEntering = false;
		} else {
			self.toggleFullViewMode(false, true);
		}
	}
	
	this.mouseWheelHandler = function (delta) {
		var stepZ = (delta > 0) ? zoomStepDistance : -zoomStepDistance;
		var targetScale = tierScale *  (1 + stepZ);
		// Debug option: console.log('targetScale: ' + targetScale);

		// Calculate target zoom for current step based on target scale for current step.
		var targetZoom = self.convertTierScaleToZoom(tierCurrent, targetScale);

		// Constrain target zoom and scale viewport display to implement.
		constrainedZ = constrainZoom(targetZoom);
		if (constrainedZ != Z.imageZ) {
			Z.zooming = (delta > 0) ? 'in' : (delta < 0) ? 'out' : 'stop';
			var sync = self.scaleTierToZoom(constrainedZ);
		}
	}
};



//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
//::::::::::::::::::::::::::::::::::: TOOLBAR FUNCTIONS ::::::::::::::::::::::::::::::::::
//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::

Z.ZoomifyToolbar = function (tbViewport) {

	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
	//:::::::::::::::::::::::::::::::::: INIT FUNCTIONS :::::::::::::::::::::::::::::::::
	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::

	// Declare variables for toolbar internal self-reference and for initialization completion.
	var self = this;
	var isInitialized = false;
	var tbViewportIDStr = tbViewport.getViewportID().toString();

	// Load toolbar skins XML file and determine selection mode setting for optional support of
	// small screen devices with large graphic files. Build names list for needed skin files.
	Z.skinPath = Z.Utils.stringRemoveTrailingSlashCharacters(Z.skinPath);
	var netConnector = new Z.NetConnector();
	netConnector.loadXML(Z.skinPath + '/' + Z.Utils.getResource('DEFAULT_SKINXMLFILE'));

	// Declare variables for Toolbar and slider.
	var tlbrH, tbS, trS, btS;
	var toolbarSkinArray = [], toolbarDimensions = [], toolbarSkinFilePaths = [], toolbarSkinSizes = [];
	var SLIDER_TEST_DURATION = parseInt(Z.Utils.getResource('DEFAULT_SLIDERTESTDURATION'), 10);
	var buttonSliderDown = false;
	var sliderInterval = null, sliderIntervalMousePt = null;
	var progressInterval = null, progressTextColor = null;
	var overrideSlider, overrideProgress, overrideLogo, overridePan, overrideReset;

	function initializeToolbar (tlbrSknDims, tlbrSknArr) {
		toolbarSkinArray = tlbrSknArr;
		// Create Toolbar display area for Toolbar buttons and set size and position.
		Z.ToolbarDisplay = Z.Utils.createContainerElement('div', 'ToolbarDisplay', 'inline-block', 'absolute', 'visible', '1px', '1px', '0px', '1px', 'none', '0px', 'transparent none', '0px', '0px', 'normal');
		tbS = Z.ToolbarDisplay.style;
		
		// Ensure toolbar is in front of contents of viewport.
		var uiElementsBaseZIndex = parseInt(Z.Utils.getResource('DEFAULT_UIELEMENTBASEZINDEX'), 10);
		tbS.zIndex = (uiElementsBaseZIndex + 1).toString();

		var toolbarBackground = new Z.Utils.Graphic('toolbarBackground', Z.skinPath, tlbrSknArr[0], '1px', '1px', '0px', '0px');
		var backAlpha = parseFloat(Z.Utils.getResource('DEFAULT_BACKGROUNDALPHA'));
		var backColorNoAlpha = Z.Utils.getResource('DEFAULT_BACKGROUNDCOLORNOALPHA');
		Z.ToolbarDisplay.appendChild(toolbarBackground.elmt);
		
		// DEV NOTE: Optional transparent toolbar background. No parameter in current release, requires skin file review.
		//Z.Utils.setOpacity(toolbarBackground.elmt, backAlpha, backColorNoAlpha);

		// Create toolbar global array to hold skin sizes from XML but use placeholders here
		// and apply actual sizes in drawLayout function called in setSizeAndPosition function.
		toolbarSkinSizes = tlbrSknDims;

		if (Z.logoVisible) {
			var toolbarLogo;
			if (!(Z.Utils.stringValidate(Z.logoCustomPath))) {
				toolbarLogo = new Z.Utils.Graphic('toolbarLogo', Z.skinPath, tlbrSknArr[7], '1px', '1px', '1px', '1px');
			} else {
				var logoPath = Z.Utils.cacheProofPath(Z.logoCustomPath);
				toolbarLogo = new Z.Utils.Graphic('toolbarLogo', logoPath, null, '1px', '1px', '1px', '1px');
			}			

			if (!Z.Utils.stringValidate(Z.logoLinkURL)) {
				toolbarLogo.elmt.setAttribute('title', Z.Utils.getResource('UI_LOGOLINKDISPLAY'));
				Z.ToolbarDisplay.appendChild(toolbarLogo.elmt);		
			} else {
				var zlogoAnchor = document.createElement('a');
				zlogoAnchor.setAttribute('href', Z.logoLinkURL);
				zlogoAnchor.setAttribute('target', Z.Utils.getResource('UI_LOGOLINKTARGET'));
				zlogoAnchor.setAttribute('title', Z.Utils.getResource('TIP_LOGO'));
				zlogoAnchor.setAttribute('outline', 'none');
				zlogoAnchor.appendChild(toolbarLogo.elmt);
				Z.ToolbarDisplay.appendChild(zlogoAnchor);
			}

			if (Z.toolbarVisible == 0 || Z.toolbarVisible == 1) {
				var logoDivider = new Z.Utils.Graphic('logoDivider', Z.skinPath, tlbrSknArr[8], '1px', '1px', '1px', '1px');
				Z.ToolbarDisplay.appendChild(logoDivider.elmt);
			}
		}

		// Add button container to handle background mouseover events instead of button mouseout events.
		var buttonContainer = Z.Utils.createContainerElement('div', 'buttonContainer', 'inline-block', 'absolute', 'visible', '1px', '1px', '0px', '0px', 'none', '0px', 'transparent none', '0px', '0px', 'normal', 'default');
		Z.ToolbarDisplay.appendChild(buttonContainer);
		Z.Utils.addEventListener(buttonContainer, 'mousedown', Z.Utils.preventDefault);
		Z.Utils.addEventListener(buttonContainer, 'mouseover', self.backgroundEventsHandler);
		Z.Utils.addEventListener(buttonContainer, 'touchstart', Z.Utils.preventDefault);

		// Add background graphic to button container to ensure IE events fire.
		var buttonBackground = new Z.Utils.Graphic('buttonBackground', Z.skinPath, tlbrSknArr[0], '1px', '1px', '0px', '0px');
		buttonContainer.appendChild(buttonBackground.elmt);

		// DEV NOTE: Zero opacity avoids interfering with option to set opacity of of toolbarBackground above.
		Z.Utils.setOpacity(buttonBackground.elmt, '0', '#FBFAFA');

		if (((Z.toolbarVisible != 0 && Z.toolbarVisible != 1) || Z.mobileDevice) && Z.minimizeVisible) {
			var buttonMinimize = new Z.Utils.Button('buttonMinimize', null, Z.skinPath, tlbrSknArr[9], tlbrSknArr[10], tlbrSknArr[11], '1px', '1px', '1px', '1px', 'mouseover', buttonEventsHandler, 'TIP_MINIMIZE');
			Z.ToolbarDisplay.appendChild(buttonMinimize.elmt);
			var buttonExpand = new Z.Utils.Button('buttonExpand', null, Z.skinPath, tlbrSknArr[12], tlbrSknArr[13], tlbrSknArr[14], '1px', '1px', '1px', '1px',  'mouseover', buttonEventsHandler, 'TIP_EXPAND');
			Z.ToolbarDisplay.appendChild(buttonExpand.elmt);
		}

		var buttonZoomOut = new Z.Utils.Button('buttonZoomOut', null, Z.skinPath, tlbrSknArr[1], tlbrSknArr[2], tlbrSknArr[3], '1px', '1px', '1px', '1px',  'mouseover', buttonEventsHandler, 'TIP_ZOOMOUT');
		buttonContainer.appendChild(buttonZoomOut.elmt);

		if (Z.sliderVisible) {
			var trackSlider = new Z.Utils.Graphic('trackSlider', Z.skinPath, tlbrSknArr[15], '1px', '1px', '0px', '0px', 'TIP_SLIDER');
			buttonContainer.appendChild(trackSlider.elmt);
			Z.Utils.addEventListener(trackSlider.elmt, 'mousedown', buttonEventsHandler);
			Z.Utils.addEventListener(trackSlider.elmt, 'touchstart', buttonEventsHandler);
			var buttonSlider = new Z.Utils.Button('buttonSlider', null, Z.skinPath, tlbrSknArr[17], tlbrSknArr[18], tlbrSknArr[19], '1px', '1px', '1px', '1px',  'mouseover', buttonEventsHandler, 'TIP_SLIDER');
			buttonContainer.appendChild(buttonSlider.elmt);
		}

		var buttonZoomIn = new Z.Utils.Button('buttonZoomIn', null, Z.skinPath, tlbrSknArr[4], tlbrSknArr[5], tlbrSknArr[6], '1px', '1px', '1px', '1px',  'mouseover', buttonEventsHandler, 'TIP_ZOOMIN');
		buttonContainer.appendChild(buttonZoomIn.elmt);

		if (Z.panButtonsVisible) {
			var panDivider = new Z.Utils.Graphic('panDivider', Z.skinPath, tlbrSknArr[20], '1px', '1px','1px', '1px');
			buttonContainer.appendChild(panDivider.elmt);
			var buttonPanLeft = new Z.Utils.Button('buttonPanLeft', null, Z.skinPath, tlbrSknArr[21], tlbrSknArr[22], tlbrSknArr[23], '1px', '1px', '1px', '1px', 'mouseover', buttonEventsHandler, 'TIP_PANLEFT');
			buttonContainer.appendChild(buttonPanLeft.elmt);
			var buttonPanUp = new Z.Utils.Button('buttonPanUp', null, Z.skinPath, tlbrSknArr[24], tlbrSknArr[25], tlbrSknArr[26], '1px', '1px', '1px', '1px', 'mouseover', buttonEventsHandler, 'TIP_PANUP');
			buttonContainer.appendChild(buttonPanUp.elmt);
			var buttonPanDown = new Z.Utils.Button('buttonPanDown', null, Z.skinPath, tlbrSknArr[27], tlbrSknArr[28], tlbrSknArr[29], '1px', '1px', '1px', '1px', 'mouseover', buttonEventsHandler, 'TIP_PANDOWN');
			buttonContainer.appendChild(buttonPanDown.elmt);
			var buttonPanRight = new Z.Utils.Button('buttonPanRight', null, Z.skinPath, tlbrSknArr[30], tlbrSknArr[31], tlbrSknArr[32], '1px', '1px', '1px', '1px', 'mouseover', buttonEventsHandler, 'TIP_PANRIGHT');
			buttonContainer.appendChild(buttonPanRight.elmt);
		}
		if (Z.resetVisible) {
			var buttonReset = new Z.Utils.Button('buttonReset', null, Z.skinPath, tlbrSknArr[33], tlbrSknArr[34], tlbrSknArr[35], '1px', '1px', '1px', '1px', 'mouseover', buttonEventsHandler, 'TIP_RESET');
			buttonContainer.appendChild(buttonReset.elmt);
		}
		
		if (Z.fullScreenVisible || Z.fullPageVisible) {
			if (Z.editMode === null) {
				var fullViewDivider = new Z.Utils.Graphic('fullViewDivider', Z.skinPath, tlbrSknArr[36], '1px', '1px', '1px', '1px');
				buttonContainer.appendChild(fullViewDivider.elmt);
			}
			var buttonFullViewExit = new Z.Utils.Button('buttonFullViewExit', null, Z.skinPath, tlbrSknArr[40], tlbrSknArr[41], tlbrSknArr[42], '1px', '1px', '1px', '1px', 'mouseover', buttonEventsHandler, 'TIP_TOGGLEFULLVIEWEXIT');
			buttonContainer.appendChild(buttonFullViewExit.elmt);
			var buttonFullView = new Z.Utils.Button('buttonFullView', null, Z.skinPath, tlbrSknArr[37], tlbrSknArr[38], tlbrSknArr[39], '1px', '1px', '1px', '1px', 'mouseover', buttonEventsHandler, 'TIP_TOGGLEFULLVIEW');
			buttonContainer.appendChild(buttonFullView.elmt);
		}
		
		if (Z.helpVisible == 1 || Z.helpVisible == 3) {
			var buttonHelp = new Z.Utils.Button('buttonHelp', null, Z.skinPath, tlbrSknArr[43], tlbrSknArr[44], tlbrSknArr[45], '1px', '1px', '1px', '1px', 'mouseover', buttonEventsHandler, 'TIP_HELP');
			buttonContainer.appendChild(buttonHelp.elmt);
		}

		if (Z.progressVisible) {
			// Create with placeholder size and position until drawLayout.
			var progressTextBox = Z.Utils.createContainerElement('div', 'progressTextBox', 'inline-block', 'absolute', 'hidden', '1px', '1px', '1px', '1px', 'none', '0px', 'transparent none', '0px', '0px', 'normal', null, true);
			var progressFontSize=toolbarSkinSizes[16];
			buttonContainer.appendChild(progressTextBox);
			var progressTextNode = document.createTextNode(Z.Utils.getResource('DEFAULT_PROGRESSTEXT'));
			progressTextBox.appendChild(Z.Utils.createCenteredElement(progressTextNode, 'progressTextBoxCenteredDiv'));
			if (progressTextColor === null) { progressTextColor = Z.Utils.getResource('DEFAULT_PROGRESSTEXTCOLOR'); }
			Z.Utils.setTextNodeStyle(progressTextNode, progressTextColor, 'verdana', progressFontSize + 'px', 'none', 'normal', 'normal', 'normal', 'normal', '1em', 'left', 'none');
			Z.Utils.disableTextInteraction(progressTextNode); // Prevent text selection.
		}

		// Add toolbar to viewer display.
		Z.ViewerDisplay.appendChild(Z.ToolbarDisplay);

		// Set toolbar size, position, and visibility.
		Z.toolbarW = toolbarSkinSizes[0];
		Z.toolbarCurrentW = (Z.toolbarW == -1) ? Z.viewerW : Z.toolbarW;
		Z.toolbarH = tlbrH = toolbarSkinSizes[1];
		var toolbarTop = (Z.toolbarPosition == 1) ? Z.viewerH - tlbrH : 0;
		self.setSizeAndPosition(Z.toolbarCurrentW, Z.toolbarH, 0, toolbarTop);

		if (tbViewport && tbViewport.getInitialized()) {			
			if (Z.toolbarVisible == 1) {
				var containerS = Z.Utils.getElementStyle(Z.pageContainer);
				var vH = parseFloat(containerS.height);
				if (isNaN(vH)) { vH = Z.ViewerDisplay.clientHeight; }
				tbViewport.setSizeAndPosition(Z.viewerW, (vH - Z.toolbarH), 0, 0);
				tbViewport.validateXYZDefaults(true);				
				tbViewport.setView(Z.initialX, Z.initialY, Z.initialZ);
			}			
			var currentZ = tbViewport.getZoom();
			syncSliderToViewport(currentZ);
		}

		show(Z.toolbarVisible == 1 || Z.toolbarVisible == 2 || Z.toolbarVisible == 4 || Z.toolbarVisible == 7);

		// Prevent event bubbling.
		Z.Utils.addEventListener(Z.ToolbarDisplay, 'mouseover', Z.Utils.stopPropagation);

		setInitialized(true);
	}



	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
	//:::::::::::::::::::::::::::::::: GET & SET FUNCTIONS :::::::::::::::::::::::::::::::
	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::

	this.getInitialized = function () {
		return getInitialized();
	}

	this.getSkinArray = function () {
		return toolbarSkinArray;
	}

	this.getSkinSizes = function () {
		return toolbarSkinSizes;
	}

	this.show = function (value) {
		show(value);
	}

	this.setVisibility = function (visible) {
		visibility(visible);
	}

	this.minimize = function (value) {
		minimize(value);
	}

	this.showProgress = function () {
		var ptB = document.getElementById('progressTextBox');
		if (ptB) {
			var ptbS = ptB.style;
			if (ptbS) {
				ptbS.display = 'inline-block';
			}
		}
	}

	this.hideProgress = function () {
		var ptB = document.getElementById('progressTextBox');
		if (ptB) {
			var ptbS = ptB.style;
			if (ptbS) {
				ptbS.display = 'none';
			}
		}
	}

	this.updateProgress = function (total, current) {
		if (Z.progressVisible) {
			if (progressInterval) { window.clearInterval(progressInterval); }
			var percentComplete;
			var ptcD = document.getElementById('progressTextBoxCenteredDiv');
			if (ptcD) {
				var ptn = ptcD.firstChild;
				if (ptn) {
					if (total == 0 || current == 0) {
						ptn.nodeValue = 'llllllllll'
						progressInterval = window.setInterval(clearProgress, parseInt(Z.Utils.getResource('DEFAULT_PROGRESSDURATION')), 10);
					} else {
						percentComplete = Math.round(100 - (current / total) * 100);
						var percCompTrunc = Math.round(percentComplete / 10);
						ptn.nodeValue = Z.Utils.stringMultiply('l', percCompTrunc);
					}
				}
			}
		}
	}

	function clearProgress () {
		window.clearInterval(progressInterval);
		progressInterval = null;
		var ptcD = document.getElementById('progressTextBoxCenteredDiv');
		if (ptcD) {
			var ptn = ptcD.firstChild;
			if (ptn) { ptn.nodeValue = ''; }
		}
	}

	this.setViewport = function (tbVwprt) {
		tbViewport = tbVwprt;
		tbViewportIDStr = tbViewport.getViewportID().toString();
	}
	
	

	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
	//:::::::::::::::::::::::::::::::::::: CORE FUNCTIONS ::::::::::::::::::::::::::::::::::::::
	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::

	function getInitialized () {
		return isInitialized;
	}

	function setInitialized (initialized) {
		isInitialized = initialized;
		if (initialized) {
			Z.Utils.validateCallback('toolbarInitialized');
			if (Z.Viewport && Z.Viewport.getInitialized() && Z.Toolbar && Z.Toolbar.getInitialized() && Z.Navigator && Z.Navigator.getInitialized()) {
				Z.Utils.validateCallback('viewerInitialized');
			}
		}
	}

	this.parseSkinXML = function (xmlDoc) {
		// Get selection mode for optional small screen graphics fileset.
		Z.skinMode = xmlDoc.getElementsByTagName('SETUP')[0].attributes.getNamedItem('SKINMODE').nodeValue;
		var skinFolder, skinSizesTag;
		
		// Debug option - forces large skins for mobile device layout testing: 
		//Z.skinMode = 2;
		
		if (Z.skinMode == 1 || (Z.skinMode == 0 && !Z.mobileDevice)) {
			skinFolder = xmlDoc.getElementsByTagName('SETUP')[0].attributes.getNamedItem('FOLDERSTANDARD').nodeValue;
			skinSizesTag = 'SIZESSTANDARD';
		} else {
			skinFolder = xmlDoc.getElementsByTagName('SETUP')[0].attributes.getNamedItem('FOLDERLARGE').nodeValue;
			skinSizesTag = 'SIZESLARGE';
		}
		
		// Get color value for progress display.
		var progressTextColorAtt = xmlDoc.getElementsByTagName('SETUP')[0].attributes.getNamedItem('PROGRESSCOLOR');
		if (typeof progressTextColorAtt !== 'undefined' && progressTextColorAtt !== null) {
			progressTextColor = xmlDoc.getElementsByTagName('SETUP')[0].attributes.getNamedItem('PROGRESSCOLOR').nodeValue;
		}
		
		// Get toolbar element dimensions.
		var toolbarSkinSizes = [];
		toolbarSkinSizes[toolbarSkinSizes.length] = parseFloat(xmlDoc.getElementsByTagName(skinSizesTag)[0].attributes.getNamedItem('TOOLBARW').nodeValue);
		toolbarSkinSizes[toolbarSkinSizes.length] = parseFloat(xmlDoc.getElementsByTagName(skinSizesTag)[0].attributes.getNamedItem('TOOLBARH').nodeValue);
		toolbarSkinSizes[toolbarSkinSizes.length] = parseFloat(xmlDoc.getElementsByTagName(skinSizesTag)[0].attributes.getNamedItem('LOGOW').nodeValue);
		toolbarSkinSizes[toolbarSkinSizes.length] = parseFloat(xmlDoc.getElementsByTagName(skinSizesTag)[0].attributes.getNamedItem('LOGOH').nodeValue);
		toolbarSkinSizes[toolbarSkinSizes.length] = parseFloat(xmlDoc.getElementsByTagName(skinSizesTag)[0].attributes.getNamedItem('DIVIDERW').nodeValue);
		toolbarSkinSizes[toolbarSkinSizes.length] = parseFloat(xmlDoc.getElementsByTagName(skinSizesTag)[0].attributes.getNamedItem('DIVIDERH').nodeValue);
		toolbarSkinSizes[toolbarSkinSizes.length] = parseFloat(xmlDoc.getElementsByTagName(skinSizesTag)[0].attributes.getNamedItem('BUTTONW').nodeValue);
		toolbarSkinSizes[toolbarSkinSizes.length] = parseFloat(xmlDoc.getElementsByTagName(skinSizesTag)[0].attributes.getNamedItem('BUTTONH').nodeValue);
		toolbarSkinSizes[toolbarSkinSizes.length] = parseFloat(xmlDoc.getElementsByTagName(skinSizesTag)[0].attributes.getNamedItem('BUTTONSPAN').nodeValue);
		toolbarSkinSizes[toolbarSkinSizes.length] = parseFloat(xmlDoc.getElementsByTagName(skinSizesTag)[0].attributes.getNamedItem('SLIDERBUTTONW').nodeValue);
		toolbarSkinSizes[toolbarSkinSizes.length] = parseFloat(xmlDoc.getElementsByTagName(skinSizesTag)[0].attributes.getNamedItem('SLIDERBUTTONH').nodeValue);
		toolbarSkinSizes[toolbarSkinSizes.length] = parseFloat(xmlDoc.getElementsByTagName(skinSizesTag)[0].attributes.getNamedItem('SLIDERTRACKW').nodeValue);
		toolbarSkinSizes[toolbarSkinSizes.length] = parseFloat(xmlDoc.getElementsByTagName(skinSizesTag)[0].attributes.getNamedItem('SLIDERTRACKH').nodeValue);
		toolbarSkinSizes[toolbarSkinSizes.length] = parseFloat(xmlDoc.getElementsByTagName(skinSizesTag)[0].attributes.getNamedItem('SLIDERSPAN').nodeValue);
		toolbarSkinSizes[toolbarSkinSizes.length] = parseFloat(xmlDoc.getElementsByTagName(skinSizesTag)[0].attributes.getNamedItem('PROGRESSW').nodeValue);
		toolbarSkinSizes[toolbarSkinSizes.length] = parseFloat(xmlDoc.getElementsByTagName(skinSizesTag)[0].attributes.getNamedItem('PROGRESSH').nodeValue);
		toolbarSkinSizes[toolbarSkinSizes.length] = parseFloat(xmlDoc.getElementsByTagName(skinSizesTag)[0].attributes.getNamedItem('PROGRESSFONTSIZE').nodeValue);

		// Get names of skin files of the Zoomify Toolbar.
		var skinMax, skinFirstAtt, skinFirst, skinLastAtt, skinLast;
		skinMax = (Z.editMode == 'edit') ? 161 : (Z.editMode == 'markup') ? 152 : (Z.imageFiltersVisible) ? 100 : (Z.screensaver || Z.tourPath || Z.slidePath || Z.slidestackPath) ? 77 : (Z.rotationVisible) ? 58 : (Z.measureVisible) ? 51 : (Z.helpVisible > 0) ? 45 : (Z.fullScreenVisible || Z.fullPageVisible) ? 45 : (Z.resetVisible) ? 35 : (Z.panButtonsVisible) ? 32 : (Z.sliderVisible) ? 19 : (Z.minimizeVisible) ? 14 : (Z.logoVisible) ? 8 : 6;
		skinFirstAtt = xmlDoc.getElementsByTagName('FILES')[0].attributes.getNamedItem('SKIN0');
		if (skinFirstAtt !== null) { skinFirst = skinFirstAtt.nodeValue; }
		skinLastAtt = xmlDoc.getElementsByTagName('FILES')[0].attributes.getNamedItem('SKIN' + skinMax.toString());
		if (skinLastAtt !== null) { skinLast = skinLastAtt.nodeValue; }
		if (typeof skinFirst !== 'undefined' && Z.Utils.stringValidate(skinFirst) && typeof skinLast !== 'undefined' && Z.Utils.stringValidate(skinLast)) {
			var xmlMissingNames = false;
			for (var i = 0, j = skinMax + 1; i < j; i++) {
				var skinCounter = xmlDoc.getElementsByTagName('FILES')[0].attributes.getNamedItem('SKIN' + i).nodeValue;
				if (Z.Utils.stringValidate(skinCounter)) {
					toolbarSkinFilePaths[i] = skinFolder + '/' + skinCounter;
				} else {
					toolbarSkinFilePaths[i] = 'null';
					xmlMissingNames = true;
				}
			}
			if (xmlMissingNames) { Z.Utils.showMessage(Z.Utils.getResource('ERROR_SKINXMLMISSINGNAMES')); }
			initializeToolbar(toolbarSkinSizes, toolbarSkinFilePaths);
		} else {
			Z.Utils.showMessage(Z.Utils.getResource('ERROR_SKINXMLINVALID'));
		}
	}

	this.setSizeAndPosition = function (width, height, left, top) {
		if (typeof width === 'undefined' || width === null) {
			width = (Z.toolbarVisible > 0) ? Z.toolbarCurrentW : 0;
		} else {
			Z.toolbarCurrentW = width;
		}
		if (typeof height === 'undefined' || height === null) { height = (Z.toolbarVisible > 0) ? tlbrH : 0; }
		if (typeof left === 'undefined' || left === null) { left = 0; }
		if (typeof top === 'undefined' || top === null) { top = (Z.toolbarPosition == 1) ? Z.viewerH - tlbrH : 0; }

		tbS = Z.ToolbarDisplay.style;
		tbS.width = width + 'px';
		tbS.height = height + 'px';
		tbS.left = left + 'px';
		tbS.top = top + 'px';
		drawLayout(width, height);
	}

	function drawLayout (width, height) {
		// Set toolbar width and height as specified in the call to this function by the
		// setSizeAndPosition function.  That function tests for null assignments and uses
		// preset values from the Skins XML file if appropriate.
		var toolbarW = width;
		var toolbarH = height;

		 // Set remaining values to the values in the Skins XML file.
		var logoW = toolbarSkinSizes[2];
		var logoH = toolbarSkinSizes[3];
		var dvdrW = toolbarSkinSizes[4];
		var dvdrH = toolbarSkinSizes[5];
		var btnW = toolbarSkinSizes[6];
		var btnH = toolbarSkinSizes[7];
		var btnSpan = toolbarSkinSizes[8];
		var sldrBtnW = toolbarSkinSizes[9];
		var sldrBtnH = toolbarSkinSizes[10];
		var sldrTrkW = toolbarSkinSizes[11];
		var sldrTrkH = toolbarSkinSizes[12];
		var sldrSpan = toolbarSkinSizes[13];
		var prgW = toolbarSkinSizes[14];
		var prgH = toolbarSkinSizes[15];

		// Calculate positioning values.
		var dx = 0;
		var logoTOffset = (toolbarH - logoH) / 2 + 1;
		var dvdrTOffset = (toolbarH - dvdrH) / 2;
		var btnTOffset = (toolbarH - btnH) / 2;
		var btnMinExpTOffset = (btnTOffset * 1.3);
		var sldrTrkTOffset = btnTOffset + 4;
		var btnSldrTOffset = btnTOffset + 2;
		var btnMinSpan = (Z.logoVisible == 1) ? 0 : btnSpan / 2;
		var btnExpSpan = (Z.logoVisible == 1) ? 0 : btnSpan / 2;
		var dvdrSpan = btnSpan - (btnW - dvdrW);
		var btnContainerMargin = 20;

		// Calculate width of button area.
		var btnCount = 2;
		var dvdrCount = 0;
		if (Z.panButtonsVisible) {
			btnCount += 4;
			dvdrCount += 1;
		}
		if (Z.resetVisible) {
			btnCount += 1;
		}
		if (Z.fullScreenVisible || Z.fullPageVisible) {
			btnCount += 1;
			dvdrCount += 1;
		}
		if (Z.helpVisible) {
			btnCount += 1;
			if (!Z.fullScreenVisible && !Z.fullPageVisible) {
				dvdrCount += 1;
			}
		}

		var btnSetW = (btnCount * btnSpan) + (dvdrCount * dvdrSpan);
		if (Z.sliderVisible) { btnSetW += sldrSpan; }

		// Validate toolbar contents fit within toolbar width. If not, implement overrides. First
		// hide slider and recalculate. Next hide, progress display.  Next, hide logo and
		// minimize and maximize buttons. Finally, hide pan buttons.
		overrideSlider = overrideProgress = overrideLogo = overridePan = false;
		var logoOffset = (Z.logoVisible == 1) ? logoW + 2 : 0;				
		var minBtnOffset = (Z.toolbarVisible != 0 && Z.toolbarVisible != 1 && Z.minimizeVisible != 0) ? btnSpan : 0;
		var logoButtonSetW = logoOffset + minBtnOffset;
		var panButtonSetW = (Z.panButtonsVisible == 1) ? (btnSpan * 4) + dvdrSpan : 0;		
		var resetButtonW = (Z.resetVisible == 1) ? btnSpan : 0;
		var toolbarContentsW = logoButtonSetW + btnContainerMargin + btnSetW + btnContainerMargin + prgW;
		if (toolbarContentsW > toolbarW) {
			overrideSlider = true;
			if ((toolbarContentsW - sldrSpan) > toolbarW) {
				overrideProgress = true;
				if ((toolbarContentsW - sldrSpan - prgW) > toolbarW) {
					overrideLogo = true;
					if ((toolbarContentsW - sldrSpan - prgW - logoButtonSetW) > toolbarW) {
						overrideReset = true;
						if ((toolbarContentsW - sldrSpan - prgW - logoButtonSetW - resetButtonW) > toolbarW) {
							overridePan = true;
							btnSetW -= panButtonSetW;
						}
						btnSetW -= resetButtonW;
					}
					logoButtonSetW = 0;
				}
				prgW = 0;
			}
			btnSetW -= sldrSpan;
		}

		// Calculate position for main button set centered in toolbar.
		var btnSetL = ((toolbarW - btnSetW) / 2) - btnContainerMargin + 3;
		
		// Set the sizes and positions of the toolbar contents.
		var bG = document.getElementById('toolbarBackground');
		if (bG) {
			bG.style.width = toolbarW + 'px';
			bG.style.height = toolbarH + 'px';
			bG.firstChild.style.width = toolbarW + 'px';
			bG.firstChild.style.height = toolbarH + 'px';
		}

		var bC = document.getElementById('buttonContainer');
		if (bC) {
			bC.style.width = (btnSetW + (btnContainerMargin * 2)) + 'px';
			bC.style.height = toolbarH + 'px';
			bC.style.left = btnSetL + 'px';
		}

		var bB = document.getElementById('buttonBackground');
		if (bB) {
			bB.style.width = toolbarW + 'px';
			Z.Utils.graphicSize(bB, parseFloat(bC.style.width), parseFloat(bC.style.height));
			bB.style.left = '0px';
		}

		var tbL = document.getElementById('toolbarLogo');
		if (tbL) {
			var tblS = tbL.style;
			if (tblS) {
				if (!overrideLogo) {
					tblS.display = 'inline-block';
					Z.Utils.graphicSize(tbL, logoW, logoH);
					tblS.left = dx + 'px';
					tblS.top = logoTOffset + 'px';
					dx += logoW + 2;
					var logoD = document.getElementById('logoDivider');
					if (logoD) {
						Z.Utils.graphicSize(logoD, dvdrW, dvdrH);
						var ldS = logoD.style;
						ldS.left = dx + 'px';
						ldS.top = dvdrTOffset + 'px';
					}
				} else {
					tblS.display = 'none';
				}
			}
		}
					
		if (Z.toolbarVisible != 0 && Z.toolbarVisible != 1) {
			var bM = document.getElementById('buttonMinimize');
			var bE = document.getElementById('buttonExpand');
			if (bM && bE) {
				var bmS = bM.style;
				var beS = bE.style;
				if (bmS && beS) {
					if (!overrideLogo) {
						bmS.display = 'inline-block';
						beS.display = 'inline-block';
						Z.Utils.buttonSize(bM, btnW, btnH);
						Z.Utils.buttonSize(bE, btnW, btnH);
						bmS.left = dx + btnMinSpan + 'px';
						bmS.top = btnMinExpTOffset + 'px';
						beS.left = dx + btnExpSpan + 'px';
						beS.top = btnMinExpTOffset + 'px';
					} else {
						bmS.display = 'none';
						beS.display = 'none';
					}
				}
			}
		}

		dx = btnContainerMargin; // Reset to adjust for placement within buttonContainer which is offset.

		var bZO = document.getElementById('buttonZoomOut');
		if (bZO) {
			Z.Utils.buttonSize(bZO, btnW, btnH);
			var bzoS = bZO.style;
			bzoS.left = dx + 'px';
			bzoS.top = btnTOffset + 'px';
			dx += btnSpan;
		}
		trS = document.getElementById('trackSlider');
		btS = document.getElementById('buttonSlider');
		if (trS && btS) {
			var trsS = trS.style;
			var btsS = btS.style;
			if (trsS && btsS) {
				if (!overrideSlider) {
					trsS.display = 'inline-block';
					btsS.display = 'inline-block';
					Z.Utils.graphicSize(trS, sldrTrkW, sldrTrkH);
					trsS.left = (dx - 2) + 'px';
					trsS.top = sldrTrkTOffset + 'px';
					Z.Utils.buttonSize(btS, sldrBtnW, sldrBtnH);
					btsS.left = parseFloat(trsS.left) + 'px';
					btsS.top = btnSldrTOffset + 'px';
					dx += sldrSpan;
				} else {
					trsS.display = 'none';
					btsS.display = 'none';
				}
			}
		}

		var bZI = document.getElementById('buttonZoomIn');
		if (bZI) {
			Z.Utils.buttonSize(bZI, btnW, btnH);
			var bziS = bZI.style;
			bziS.left = dx + 'px';
			bziS.top = btnTOffset + 'px';
			dx += btnSpan + 1;
		}
		if (!overridePan) {
			var pnD = document.getElementById('panDivider');
			if (pnD) {
				Z.Utils.graphicSize(pnD, dvdrW, dvdrH);
				var pndS = pnD.style;
				pndS.left = dx + 'px';
				pndS.top = dvdrTOffset + 'px';
				dx += dvdrSpan;
				var bPL = document.getElementById('buttonPanLeft');
				if (bPL) {
					Z.Utils.buttonSize(bPL, btnW, btnH);
					var bplS = bPL.style;
					bplS.left = dx + 'px';
					bplS.top = btnTOffset + 'px';
					dx += btnSpan;
				}
				var bPU = document.getElementById('buttonPanUp');
				if (bPU) {
					Z.Utils.buttonSize(bPU, btnW, btnH);
					var bpuS = bPU.style;
					bpuS.left = dx + 'px';
					bpuS.top = btnTOffset + 'px';
					dx += btnSpan;
				}
				var bPD = document.getElementById('buttonPanDown');
				if (bPD) {
					Z.Utils.buttonSize(bPD, btnW, btnH);
					var bpdS = bPD.style;
					bpdS.left = dx + 'px';
					bpdS.top = btnTOffset + 'px';
					dx += btnSpan;
				}
				var bPR = document.getElementById('buttonPanRight');
				if (bPR) {
					Z.Utils.buttonSize(bPR, btnW, btnH);
					var bprS = bPR.style;
					bprS.left = dx + 'px';
					bprS.top = btnTOffset + 'px';
					dx += btnSpan;
				}
			}
		}
		if (!overrideReset) {
			var bR = document.getElementById('buttonReset');
			if (bR) {
				Z.Utils.buttonSize(bR, btnW, btnH);
				var brS = bR.style;
				brS.left = dx + 'px';
				brS.top = btnTOffset + 'px';
				dx += btnSpan + 1;
			}
		}

		var fvD = document.getElementById('fullViewDivider');
		if (fvD) {
			Z.Utils.graphicSize(fvD, dvdrW, dvdrH);
			var fvdS = fvD.style;
			fvdS.left = dx + 'px';
			fvdS.top = dvdrTOffset + 'px';
			dx += dvdrSpan;
		}
		var bFVE = document.getElementById('buttonFullViewExit');
		if (bFVE) {
			Z.Utils.buttonSize(bFVE, btnW, btnH);
			var bfveS = bFVE.style;
			bfveS.left = dx + 'px';
			bfveS.top = btnTOffset + 'px';
			
			// Set full view or full view exit button visible based on full view status.
			bfveS.display = (Z.fullView) ? 'inline-block' : 'none';
		}
		var bFV = document.getElementById('buttonFullView');
		if (bFV) {
			Z.Utils.buttonSize(bFV, btnW, btnH);
			var bfvS = bFV.style;
			bfvS.left = dx + 'px';
			bfvS.top = btnTOffset + 'px';			
			dx += btnSpan + 1;
			
			// Set measure or measure exit button visible based on full view status.
			bfvS.display = (Z.fullView) ? 'none' : 'inline-block';
		}
		
		if (Z.helpVisible == 1 || Z.helpVisible == 3) {
			var bH = document.getElementById('buttonHelp');
			if (bH) {
				Z.Utils.buttonSize(bH, btnW, btnH);
				var bhS = bH.style;
				bhS.left = dx + 'px';
				bhS.top = btnTOffset + 'px';
			}
		}

		var ptB = document.getElementById('progressTextBox');
		if (ptB) {
			var ptbS = ptB.style;
			if (ptbS) {
				if (!overrideProgress) {
					ptbS.display = 'inline-block';
					ptbS.width = prgW + 'px';
					ptbS.height = prgH + 'px';
					ptbS.left = (toolbarW - parseFloat(bC.style.left) - parseFloat(ptbS.width)) + 'px';
					ptbS.top = ((toolbarH - parseFloat(ptbS.height)) / 2) + 'px';
				} else {
					ptbS.display = 'none';
				}
			}
		}
	}

	function show (value) {
		if ((Z.toolbarVisible < 4 && !Z.mobileDevice) || Z.toolbarVisible == 8) {
			visibility(value);
		} else {
			minimize(!value);
		}
	}

	function visibility (visible) {
		if (tbS) {
			if (visible) {
				tbS.display = 'inline-block';
			} else {
				tbS.display = 'none';
			}
		}
	}

	function minimize (value) {
		Z.ToolbarMinimized = value;
		if (tbS) {
			var bC = document.getElementById('buttonContainer');
			var bG = document.getElementById('toolbarBackground');
			var bM = document.getElementById('buttonMinimize');
			var bE = document.getElementById('buttonExpand');
			var logoD = document.getElementById('logoDivider');
			var minW = 0;
			if (bE && !overrideLogo) { minW = parseFloat(bE.style.left) + parseFloat(bE.style.width) + 4; }
			
			var expW = Z.toolbarCurrentW;
			if (value) {
				if (bC) { bC.style.display = 'none'; }
				if (bM && bE && !overrideLogo) {
					if (logoD) { logoD.style.display = 'none'; }
					bM.style.display = 'none';
					bE.style.display = 'inline-block';
				}
				tbS.width = minW + 'px';
				if (bG) { bG.style.width = minW + 'px'; }
			} else {
				if (bC) { bC.style.display = 'inline-block'; }
				if (bM && bE && !overrideLogo) {
					if (logoD) { logoD.style.display = 'inline-block'; }
					bM.style.display = 'inline-block';
					bE.style.display = 'none';
				}
				tbS.width = expW + 'px';
				if (bG) { bG.style.width = expW + 'px'; }
			}
		}
	}

	this.syncSliderToViewport = function (imageZ) {
		syncSliderToViewport(imageZ);
	}

	function syncSliderToViewport (imageZ) {
		if (trS && btS) {
			var imageSpan = Z.maxZ - Z.minZ;
			var sliderPercent = (imageZ - Z.minZ) / imageSpan;
			var trackL = parseFloat(trS.style.left);
			var trackR = parseFloat(trS.style.left) + parseFloat(trS.style.width) - parseFloat(btS.style.width);
			var trackSpan = trackR - trackL;
			var sliderPosition = (sliderPercent * trackSpan) + trackL;
			btS.style.left = sliderPosition + 'px';
		}
	}

	function sliderSnap (event) {
		if (trS) {
			var sliderClick;
			var tsPt = Z.Utils.getElementPosition(trS);
			sliderClick = event.clientX - tsPt.x;
			sliderClick = Z.Utils.getMousePosition(event).x - tsPt.x;
		
			var sliderZoom = calculateSliderZoom(sliderClick, 0, parseFloat(trS.style.width));
			if (sliderZoom < Z.minZ + 0.1) { sliderZoom = Z.minZ; }
			if (sliderZoom > Z.maxZ - 0.1) { sliderZoom = Z.maxZ; }
			
			var delta = sliderZoom - tbViewport.getZoom();
			Z.zooming = (delta > 0) ? 'in' : (delta < 0) ? 'out' : 'stop';
			tbViewport.scaleTierToZoom(sliderZoom);
			Z.zooming = 'stop';
			
			tbViewport.updateView();
		}
	}

	function sliderSlideStart (event) {
		if (btS) {
			buttonSliderDown = true;
			var mPt = Z.Utils.getMousePosition(event);
			btS.mouseXPrior = mPt.x;
			btS.mouseYPrior = mPt.y;
		}
	}

	function sliderSlide () {
		if (trS && btS) {
			var trackL = parseFloat(trS.style.left);
			var trackR = parseFloat(trS.style.left) + parseFloat(trS.style.width) - parseFloat(btS.style.width);
			var sliderPosition = parseFloat(btS.style.left) + (sliderIntervalMousePt.x - btS.mouseXPrior);
			if (sliderPosition < trackL) {
				sliderPosition = trackL;
			} else if (sliderPosition > trackR) {
				sliderPosition = trackR;
			} else {
				btS.mouseXPrior = sliderIntervalMousePt.x;
			}
			btS.style.left = sliderPosition + 'px';
			var sliderZoom = calculateSliderZoom(sliderPosition, trackL, trackR);
			
			var delta = sliderZoom - tbViewport.getZoom();
			Z.zooming = (delta > 0) ? 'in' : (delta < 0) ? 'out' : 'stop';
			
			tbViewport.scaleTierToZoom(sliderZoom);
		}
	}

	function sliderSlideEnd () {
		buttonSliderDown = false;
		Z.zooming = 'stop';
		tbViewport.updateView();
	}

	function calculateSliderZoom (sliderPosition, trkL, trkR) {
		var trackSpan = trkR - trkL;
		var sliderPercent = (sliderPosition - trkL) / trackSpan;
		var imageSpan = Z.maxZ - Z.minZ;
		var sliderZoom = Z.minZ + (imageSpan * sliderPercent);
		return sliderZoom;
	}



	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
	//:::::::::::::::::::::::::::::::::::::: EVENT FUNCTIONS :::::::::::::::::::::::::::::::::::
	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::

	this.buttonEventsHandler = function (event) {
		buttonEventsHandler(event);
	}
	
	function buttonEventsHandler (event) {		
		// Handle all button events and graphic states by clearing all event handlers on exit
		// and resetting this handler as event broker. Prevent right mouse button use. Note that
		// call to setToolbarDefaults is redundant vs call by background mouseover handler 
		// only if move slowly between buttons, not if move fast or if move directly off toolbar.
		
		// Get needed values.
		var event = Z.Utils.event(event);
		if (event) {				
			var eventType = event.type;
			var eventTarget = Z.Utils.target(event);
			if (eventTarget) {
				var targetBtn = eventTarget.parentNode;
				if (targetBtn) { 
					var targetBtnOrig = targetBtn;
					tbID = targetBtn.id;
				}
			}
			var relatedTarget = Z.Utils.relatedTarget(event);
		}
		
		// Prevent conflicting zoom-and-pan function calls and clear mask, if any.
		if (eventType == 'mousedown' && tbViewport) { 
			tbViewport.zoomAndPanAllStop(false, true);
			if (Z.maskingSelection && Z.maskClearOnUserAction) { tbViewport.clearMask(); }
		}

		// Prevent events if optional parameter set, or if due to choicelist navigation, right-click, or copy menu on mobile OS.
		if (Z.interactivityOff && (eventType == 'mousedown' || eventType == 'mouseup') && (tbID != 'buttonRotateClockwise' && tbID != 'buttonRotateCounterwise')) { return; }
		if (relatedTarget && (relatedTarget == '[object HTMLSelectElement]' || relatedTarget == '[object HTMLOptionElement]')) { return; }
		if (Z.Utils.isRightMouseButton(event)) { return; }
		if (Z.touchSupport) { event.preventDefault(); }

		// If event firing on viewport if mouse dragged off slider button, reassign target to slider button to prevent buttonGraphicsUpdate function from setting visibility of viewport elements.
		if (tbID == 'viewportContainer' || buttonSliderDown) { 
			targetBtn = document.getElementById('buttonSlider'); 
			if (targetBtn) { tbID = targetBtn.id; }
		}
		
		// Update button graphics.		
		buttonGraphicsUpdate(targetBtn, eventType);	
		
		// Handle events.
		if (tbID && tbID != 'buttonBackground' && eventType) {
		
			switch(eventType) {
				case 'mouseover' :
					Z.Utils.removeEventListener(targetBtn.childNodes[0], 'mouseover', buttonEventsHandler);
					Z.Utils.addEventListener(targetBtn.childNodes[1], 'mousedown', buttonEventsHandler);
					Z.Utils.addEventListener(targetBtn.childNodes[1], 'mouseout', buttonEventsHandler);
					if (buttonSliderDown && targetBtnOrig) { Z.Utils.addEventListener(targetBtnOrig.childNodes[0], 'mouseup', buttonEventsHandler); }
					break;
				case 'mousedown' :		
					if (tbID != 'trackSlider') { // Slider handled in event manager below.
						Z.Utils.removeEventListener(targetBtn.childNodes[1], 'mousedown', buttonEventsHandler);
						Z.Utils.removeEventListener(targetBtn.childNodes[1], 'mouseout', buttonEventsHandler);
						Z.Utils.addEventListener(targetBtn.childNodes[2], 'mouseup', buttonEventsHandler);
						Z.Utils.addEventListener(targetBtn.childNodes[2], 'mouseout', buttonEventsHandler);
						if (tbID == 'buttonSlider') {
							sliderSlideStart(event);
							sliderMouseMoveHandler(event); // Run once so values are defined at first movement.
							Z.Utils.addEventListener(document, 'mousemove', sliderMouseMoveHandler);
							if (!sliderInterval) { sliderInterval = window.setInterval(sliderSlide, SLIDER_TEST_DURATION); }
							Z.Utils.addEventListener(document, 'mouseup', buttonEventsHandler);
						}
					}
					if (tbViewport) { buttonEventsManager(event, tbID); }
					break;
				case 'mouseup' :
					Z.Utils.removeEventListener(targetBtn.childNodes[2], 'mouseup', buttonEventsHandler);
					Z.Utils.removeEventListener(targetBtn.childNodes[2], 'mouseout', buttonEventsHandler);
					Z.Utils.addEventListener(targetBtn.childNodes[1], 'mousedown', buttonEventsHandler);
					Z.Utils.addEventListener(targetBtn.childNodes[1], 'mouseout', buttonEventsHandler);
					if (buttonSliderDown && targetBtnOrig) { Z.Utils.removeEventListener(targetBtnOrig.childNodes[0], 'mouseup', buttonEventsHandler); }
					if (tbViewport) { buttonEventsManager(event, tbID); }
					break;
				case 'mouseout' :
					Z.Utils.removeEventListener(targetBtn.childNodes[1], 'mousedown', buttonEventsHandler);
					Z.Utils.removeEventListener(targetBtn.childNodes[1], 'mouseout', buttonEventsHandler);
					Z.Utils.addEventListener(targetBtn.childNodes[0], 'mouseover', buttonEventsHandler);
					if (tbViewport) { buttonEventsManager(event, tbID); }
					break;
				case 'touchstart' :
					if (tbID == 'buttonSlider') {
						sliderSlideStart(event);
						sliderTouchMoveHandler(event); // Run once so values are defined at first movement.
						Z.Utils.addEventListener(document, 'touchmove', sliderTouchMoveHandler);
						if (!sliderInterval) { sliderInterval = window.setInterval(sliderSlide, SLIDER_TEST_DURATION); }
					}
					Z.Utils.addEventListener(targetBtn, 'touchend', buttonEventsHandler);
					Z.Utils.addEventListener(targetBtn, 'touchcancel', buttonEventsHandler);
					if (tbViewport) { buttonEventsManager(event, tbID); }
					break;
				case 'touchend' :
					Z.Utils.addEventListener(targetBtn, 'touchstart', buttonEventsHandler);
					if (tbViewport) { buttonEventsManager(event, tbID); }
					break;
				case 'touchcancel' :
					Z.Utils.addEventListener(targetBtn, 'touchstart', buttonEventsHandler);
					if (tbViewport) { buttonEventsManager(event, tbID); }
					break;
				case 'MSPointerDown' :
					if (tbID == 'buttonSlider') {
						sliderSlideStart(event);
						sliderTouchMoveHandler(event); // Run once so values are defined at first movement.
						Z.Utils.addEventListener(document, 'MSPointerMove', sliderTouchMoveHandler);
						if (!sliderInterval) { sliderInterval = window.setInterval(sliderSlide, SLIDER_TEST_DURATION); }
					}
					Z.Utils.addEventListener(targetBtn, 'MSPointerUp', buttonEventsHandler);
					if (tbViewport) { buttonEventsManager(event, tbID); }
					break;
				case 'MSPointerUp' :
					Z.Utils.addEventListener(targetBtn, 'MSPointerDown', buttonEventsHandler);
					if (tbViewport) { buttonEventsManager(event, tbID); }
					break;
			}
		}
	}
	
	function buttonEventsManager (event, tbID) {
		var eventType = event.type;
		if (eventType == 'mousedown' || eventType == 'touchstart') {
			var isAltKey = event.altKey;
			
			// Remove editing cursor from any current text region and position current edit mode indicator.
			textElementRemoveFocus();
			
			switch (tbID) {
				case 'buttonMinimize' :
					self.minimize(true);
					if (Z.Navigator) { Z.Navigator.setVisibility(false); }
					break;
				case 'buttonExpand' :
					self.minimize(false);
					if (Z.Navigator) { Z.Navigator.setVisibility(true); }
					break;
				case 'buttonZoomOut' :
					if (!isAltKey) { tbViewport.zoom('out'); }			
					break;
				case 'buttonSlider' :
					// Handled in buttonEventsHandler due to need to set values (buttonSliderDown, mouse position coordinates) prior to handler updating.
					break;
				case 'trackSlider' :
					sliderSnap(event);
					break;
				case 'buttonZoomIn' :
					if (!isAltKey) { tbViewport.zoom('in'); }
					break;
				case 'buttonPanLeft' :
					tbViewport.pan('left');
					break;
				case 'buttonPanUp' :
					tbViewport.pan('up');
					break;
				case 'buttonPanDown' :
					tbViewport.pan('down');
					break;
				case 'buttonPanRight' :
					tbViewport.pan('right');
					break;
				case 'buttonReset' :
					tbViewport.reset(isAltKey);
					break;
					
				case 'buttonFullView' :
					// DEV NOTE: Function called on mouseup to avoid conflict with fullscreen mode change processing.
					//tbViewport.toggleFullViewMode(true);
					break;					
				case 'buttonFullViewExit' :
					// DEV NOTE: Function called on mouseup to avoid conflict with fullscreen mode change processing.
					//tbViewport.toggleFullViewMode(false);
					break;
					
				case 'buttonHelp' :
					// Help is provided in four ways: viewer help for toolbar button, viewer help + annotation viewing help for toolbar button in annotation viewing mode, 
					// markup editing help for markup button in markup editing mode, and annotation editing help for annotation panel button in annotation editing mode.
					if (Z.annotations && Z.editMode === null) {
						// Viewer help + annotation viewing help for toolbar button in annotation viewing mode.
						Z.Utils.showHelp(Z.Utils.getResource('CONTENT_HELPTOOLBAR') + Z.Utils.getResource('CONTENT_HELPCONCATENATOR') + Z.Utils.getResource('CONTENT_HELPANNOTATIONVIEWING'));
					} else {
						// Viewer help for toolbar button.
						Z.Utils.showHelp(Z.Utils.getResource('CONTENT_HELPTOOLBAR'));
					}
					break;
			}
		} else if (eventType == 'mouseup' || eventType == 'touchend' || eventType == 'touchcancel') {
			if (tbID == 'buttonSlider' || buttonSliderDown) {
				if (sliderInterval) {
					window.clearInterval(sliderInterval);
					sliderInterval = null;
				}
				setToolbarDefaults();
				sliderSlideEnd();
			} else if (tbID == 'buttonZoomOut' || tbID == 'buttonZoomIn') {
				tbViewport.zoom('stop');			
				// Optional means to display Viewer global variable values when debug parameter is not set in web page.
				if (Z.debug == 0 && tbID == 'buttonZoomOut' && isAltKey) { Z.Utils.showGlobals(); }
				// Optional means to toggle between edit and view modes.
				if (tbID == 'buttonZoomIn' && isAltKey) { tbViewport.toggleEditMode(); }
			} else if (tbID == 'buttonPanLeft' || tbID == 'buttonPanRight') {
				tbViewport.pan('horizontalStop');
				// Optional means to toggle between smooth and normal pan modes.
				if (tbID == 'buttonPanLeft' && isAltKey) { tbViewport.toggleSmoothPan(); }
			} else if (tbID == 'buttonPanUp' || tbID == 'buttonPanDown') {
				tbViewport.pan('verticalStop');
			} else if (tbID == 'buttonFullView') {
				// DEV NOTE: Function called on mouseup to avoid conflict with fullscreen mode change processing.
				tbViewport.toggleFullViewMode(true);
			} else if (tbID == 'buttonFullViewExit') {
				// DEV NOTE: Function called on mouseup to avoid conflict with fullscreen mode change processing.
				tbViewport.toggleFullViewMode(false);
			}
		} else if (eventType == 'mouseout') {
			if (tbID == 'buttonZoomOut' || tbID == 'buttonZoomIn') {
				tbViewport.zoom('stop');
			} else if (tbID == 'buttonPanLeft' || tbID == 'buttonPanRight') {
				tbViewport.pan('horizontalStop');
			} else if (tbID == 'buttonPanUp' || tbID == 'buttonPanDown') {
				tbViewport.pan('verticalStop');
			}
		}
	}	

	this.backgroundEventsHandler = function (event) {
		// Background mouseover event is backup for mouseout of buttons.
		var event = Z.Utils.event(event);
		var relatedTarget = Z.Utils.relatedTarget(event);
		if (relatedTarget) {
			var targetBtn = relatedTarget.parentNode;
			if (targetBtn) {
				var tbID = targetBtn.id;
				if (tbID) {
					if (!buttonSliderDown && tbID.indexOf('button') != -1 && tbID.indexOf('buttonContainer') == -1) {
						Z.Utils.setButtonDefaults(relatedTarget.parentNode);
					}
				}
			}
		}
	}
	
	function setToolbarDefaults () {
		if (buttonSliderDown) {
			Z.Utils.removeEventListener(document, 'mousemove', sliderMouseMoveHandler);
			Z.Utils.removeEventListener(document, 'mouseup', buttonEventsHandler);
			Z.Utils.removeEventListener(document, 'touchmove', sliderTouchMoveHandler);
		}
		var toolbarChildren = Z.ToolbarDisplay.childNodes;
		for (var i = 0, j = toolbarChildren.length; i < j; i++) {
			var target =  toolbarChildren[i];
			var tID = target.id;
			if (tID && tID.indexOf('button') != -1) {
				if (tID != 'buttonContainer' && tID != 'buttonContainerImageFilter') {
					Z.Utils.setButtonDefaults(target);
				} else {
					var targetChildren = target.childNodes;
					for (var k = 0, m = targetChildren.length; k < m; k++) {
						var targetSub = targetChildren[k];
						var tIDS = targetSub.id;
						if (tIDS && tIDS.indexOf('button') != -1) {
							Z.Utils.setButtonDefaults(targetSub);
						}
					}
				}
			}
		}
	}
	
	function sliderMouseMoveHandler (event) {
		sliderIntervalMousePt = new Z.Utils.Point(event.clientX, event.clientY);
	}

	function sliderTouchMoveHandler (event) {
		var touch = Z.Utils.getFirstTouch(event);
		if (touch) {
			var target = touch.target;
			sliderIntervalMousePt = new Z.Utils.Point(touch.pageX, touch.pageY);
		}
	}

	function buttonGraphicsUpdate (targetBtn, eT) {	
		if (targetBtn.id.indexOf('button') != -1 && targetBtn.id.indexOf('buttonContainer') == -1) {
			var iU = targetBtn.firstChild;
			var iO = targetBtn.childNodes[1];
			var iD = targetBtn.childNodes[2];
			if (iU && iO && iD) {
				var iuS = iU.style;
				var ioS = iO.style;
				var idS = iD.style;
				iuS.visibility = ioS.visibility = idS.visibility = 'hidden';
				// First line assigns priority to slider button mousedown state over mouse out/over/up events of other buttons.
				if (eT == 'mouseover' && targetBtn.id == 'buttonSlider' && buttonSliderDown) {
					idS.visibility = 'visible';
				} else if (eT == 'mouseover' || eT == 'mouseup') {
					ioS.visibility = 'visible';
				} else if (eT == 'mousedown' || eT == 'mousemove' || eT == 'touchstart' || eT == 'MSPointerDown') {
					idS.visibility = 'visible';
				} else if (eT == 'mouseout' || eT == 'touchend' || eT == 'touchcancel' || eT == 'MSPointerUp') {
					iuS.visibility = 'visible';
				}
			}
		}
	}	
		
	function textElementRemoveFocus () {		
		var elmt = document.activeElement.id;				
		if (Z.Utils.stringValidate(elmt) && (elmt == 'poiNameTextElement' + tbViewportIDStr || elmt == 'labelNameTextElement' + tbViewportIDStr || elmt == 'captionTextElement' || elmt == 'tooltipTextElement' || elmt == 'clickURLTextElement' || elmt == 'noteNameTextElement' + tbViewportIDStr || elmt == 'noteTextElement' + tbViewportIDStr)) {
			var currentTextRegion = document.getElementById(elmt);
			currentTextRegion.blur();
		}
	}
};



//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
//::::::::::::::::::::::::::::::::::: NAVIGATOR FUNCTIONS :::::::::::::::::::::::::::::::
//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::

Z.ZoomifyNavigator = function (navViewport) {

	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
	//::::::::::::::::::::::::::::::::::::: INIT FUNCTIONS ::::::::::::::::::::::::::::::::::::
	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::

	// Declare variables for navigator internal self-reference and initialization completion.
	var self = this;
	var isInitialized = false;
	var navViewportIDStr = navViewport.getViewportID().toString();
	var validateNavigatorGlobalsInterval;

	// Declare variables for navigator display.
	var nD, ndS, nB, nbS, niC, nicS, nI, nR, nrS;
	var navigatorImage;
	var navigatorImages = [];

	// Declare and set variables local to navigator for size and position.
	var navW = Z.navigatorW;
	var navH = Z.navigatorH;
	var navL = Z.navigatorL;
	var navT = Z.navigatorT;
	var navFit = Z.navigatorFit;
	var navImageW, navImageH = null;

	// Load Zoomify Image thumbnail.
	var navigatorImagePath;
	loadNavigatorImage(initializeNavigator);
	
	this.initializeNavigator = function (placeholder, image) {
		initializeNavigator(placeholder, image);
	}

	function initializeNavigator (placeholder, image) {
		// Navigator thumbnail will be received in loadNavigatorImage function via navigator.src assignment, 
		// unless tileSource is ZoomifyImageFile, in which case thumbnail will be received via image parameter 
		// of this function serving as success function for loadNavigatorImage function.
		if (Z.tileSource == 'ZoomifyImageFile') { navigatorImage = image; }
		
		// Verify image load completion.
		var testImageContainer = Z.Utils.createContainerElement('div', 'testImageContainer', 'inline-block', 'absolute', 'hidden', navW + 'px', navH + 'px', '0px', '0px', 'none', '0px', 'transparent none', '0px', '0px', 'normal', null, true);
		testImageContainer.appendChild(navigatorImage);
		testImageContainer.removeChild(navigatorImage);
		testImageContainer = null;
		var tW = navigatorImage.width;
		var tH = navigatorImage.height;		
		if (tW != 0 && tH != 0) {
		
			// Create navigator display to contain background, image, and rectangle.
			Z.NavigatorDisplay = Z.Utils.createContainerElement('div', 'NavigatorDisplay', 'inline-block', 'absolute', 'hidden', navW + 'px', navH + 'px', navL + 'px', navT + 'px', 'solid', '1px', 'transparent none', '0px', '0px', 'normal', null, true);
			nD = Z.NavigatorDisplay;
			ndS = nD.style;
			if (Z.slideshow) { Z.Utils.setOpacity(nD, 0); }
			
			// Ensure navigator is in front of contents of viewport.
			var uiElementsBaseZIndex = parseInt(Z.Utils.getResource('DEFAULT_UIELEMENTBASEZINDEX'), 10);
			ndS.zIndex = (uiElementsBaseZIndex + 2).toString();

			// Create background and set transparency.
			var backAlpha = parseFloat(Z.Utils.getResource('DEFAULT_BACKGROUNDALPHA'));
			var backColor = Z.Utils.getResource('DEFAULT_BACKGROUNDCOLOR');
			var backColorNoAlpha = Z.Utils.getResource('DEFAULT_BACKGROUNDCOLORNOALPHA');
			var navigatorBackground = Z.Utils.createContainerElement('div', 'navigatorBackground', 'inline-block', 'absolute', 'hidden', navW + 'px', navH + 'px', '0px', '0px', 'none', '0px', backColor, '0px', '0px', 'normal', null, true);
			Z.Utils.setOpacity(navigatorBackground, backAlpha, backColorNoAlpha);
			Z.NavigatorDisplay.appendChild(navigatorBackground);
			nB = navigatorBackground;
			nbS = nB.style;

			// Add thumbnail image previously loaded.
			var navigatorImageContainer = Z.Utils.createContainerElement('div', 'navigatorImageContainer', 'inline-block', 'absolute', 'hidden', navW + 'px', navH + 'px', '0px', '0px', 'none', '0px', 'transparent none', '0px', '0px', 'normal', null, true);
			navigatorImageContainer.appendChild(navigatorImage);
			navigatorImage.alt = Z.Utils.getResource('UI_NAVIGATORACCESSIBILITYALTATTRIBUTE');
			Z.NavigatorDisplay.appendChild(navigatorImageContainer);
			niC = navigatorImageContainer;
			nicS = niC.style;
			nI = navigatorImage;
			var niW = nI.width;
			var niH = nI.height;
			
			// Create rectangle to indicate position within image of current viewport view.
			var navigatorRectangle = Z.Utils.createContainerElement('div', 'navigatorRectangle', 'inline-block', 'absolute', 'hidden', navW+1 + 'px', navH+1 + 'px', navL + 'px', navT + 'px', 'solid', '1px', 'transparent none', '0px', '0px', 'normal', null, true);
			navigatorRectangle.style.borderColor = Z.Utils.stringValidateColorValue(Z.navigatorRectangleColor);
			Z.NavigatorDisplay.appendChild(navigatorRectangle);
			nR = navigatorRectangle;
			nrS = nR.style;

			// Add navigator to viewer display and set size, position, visibility, and zIndex.
			Z.ViewerDisplay.appendChild(Z.NavigatorDisplay);
			
			// DEV NOTE: Appending line above causes dimensions of nI to be 0 in IE11. Workaround
			// is to save values before line above and pass them into setSizeAndPosition function below.
			setSizeAndPosition(navW, navH, navL, navT, navFit, niW, niH);			
			visibility(Z.navigatorVisible == 1 || Z.navigatorVisible == 2);
						
			// Enable mouse, initialize navigator, sync to viewport.
			// Prevent object dragging and bubbling.
			Z.Utils.addEventListener(nD, 'mouseover', Z.Utils.stopPropagation);
			Z.Utils.addEventListener(nD, 'mousedown', navigatorMouseDownHandler);
			Z.Utils.addEventListener(nD, 'touchstart', navigatorTouchStartHandler);
			Z.Utils.addEventListener(nD, 'touchmove', navigatorTouchMoveHandler);
			Z.Utils.addEventListener(nD, 'touchend', navigatorTouchEndHandler);
			Z.Utils.addEventListener(nD, 'touchcancel', navigatorTouchCancelHandler);
	
			setInitialized(true);
			syncToViewport(); // Method also called in setSizeAndPosition | drawLayout above but that is prior to full initialization of navigator.
		
		} else {
			var navigatorImageLoadedTimer = window.setTimeout( function () { initializeNavigator(placeholder, image); }, 100);
		}
	}

	function loadNavigatorImage (successFunction, multiViewport) {
		var oneVP = (typeof multiViewport !== "undefined" && multiViewport !== null) ? false : true;
		var navVP = (oneVP) ? navViewport : multiViewport;
		
		if (Z.tileSource == 'ZoomifyImageFile') {
			navigatorImagePath = navVP.formatTilePath(0, 0, 0);
		} else if (Z.tileSource == 'ZoomifyImageFolder') {
			navigatorImagePath = Z.Utils.cacheProofPath(navVP.getImagePath() + '/TileGroup0/' + '0-0-0.' + Z.tileType);
		}		
		navigatorImage = null;
		navigatorImage = new Image();
		navigatorImage.onload = successFunction;
		navigatorImage.onerror = navigatorImageLoadingFailed;
		
		if (navigatorImagePath != 'offsetLoading') {
			//if (!oneVP) {
			//	navigatorImages[navigatorImages.length] = { id:multiViewport.getViewportID().toString(), image:navigatorImage };
			//}			
			if (Z.tileSource == 'ZoomifyImageFile') {
				var navNetConnector = new Z.NetConnector();
				navNetConnector.loadImage(navigatorImagePath, Z.Utils.createCallback(null, successFunction), 'navigator', null);
			} else {
				navigatorImage.src = navigatorImagePath;
			}
		} else {
			var navigatorImageTimer = window.setTimeout( function () { loadNavigatorImage(successFunction); }, 100);
		}
	}

	this.setImage = function (imagePath) {
		if (niC && navigatorImage && niC.childNodes.length > 0) {
			niC.innerHTML = '';
		}		
		if (typeof navigatorImages === 'undefined' || navigatorImages === null || navigatorImages.length == 0) {
			loadNavigatorImage(reinitializeNavigator);
		} else {
			var index = Z.Utils.arrayIndexOfObjectValue(navigatorImages, 'id', navViewportIDStr);
			if (index != -1) {
				navigatorImage = navigatorImages[index].image;
				reinitializeNavigator(navigatorImage);
			}
		}
	}

	function reinitializeNavigator (image) {
		if (Z.NavigatorDisplay) {
			if (Z.slideshow) { Z.Utils.setOpacity(Z.NavigatorDisplay, 0); }
			if (Z.tileSource == 'ZoomifyImageFile') { navigatorImage = image; }
			
			if (niC && navigatorImage && navigatorImage.width > 0 && navigatorImage.height > 0) {
				// DEV NOTE: Appending line above causes dimensions of nI to be 0 in IE11. Workaround is to save values before line above and pass them into setSizeAndPosition function below.
				var niW = navigatorImage.width;
				var niH = navigatorImage.height;
				niC.appendChild(navigatorImage);
				nI = Z.NavigatorDisplay.childNodes[1].firstChild; // Thumbnail.
				setSizeAndPosition(navW, navH, navL, navT, navFit, niW, niH);
				var componentsVisible = ((Z.ToolbarDisplay && Z.ToolbarDisplay.style.display == 'inline-block' && !Z.ToolbarMinimized) || (typeof slideList !== 'undefined' && slideList !== null && slideList.style.visibility == 'visible'));
				visibility((Z.navigatorVisible == 1 || Z.navigatorVisible == 2) && componentsVisible);		
				var uiElementsBaseZIndex = parseInt(Z.Utils.getResource('DEFAULT_UIELEMENTBASEZINDEX'), 10);
				Z.NavigatorDisplay.style.zIndex = (uiElementsBaseZIndex + 2).toString();
				syncToViewport();
			} else {
				var navigatorImageReinitializationTimer = window.setTimeout( function () { reinitializeNavigator(); }, 100);
			}
		}
	}



	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
	//:::::::::::::::::::::::::::::::::: GET & SET FUNCTIONS ::::::::::::::::::::::::::::::::::
	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::

	this.getInitialized = function () {
		return getInitialized();
	}

	function getInitialized () {
		return isInitialized;
	}

	function setInitialized (initialized) {
		isInitialized = initialized;
		if (initialized) {
			Z.Utils.validateCallback('navigatorInitialized');
			if (Z.Viewport && Z.Viewport.getInitialized() && Z.Toolbar && Z.Toolbar.getInitialized() && Z.Navigator && Z.Navigator.getInitialized()) {
				Z.Utils.validateCallback('viewerInitialized');
			}
		}
	}

	this.setVisibility = function (visible) {
		visibility(visible);
	}

	this.syncToViewport = function () {
		syncToViewport();
	}

	this.syncNavigatorRectangleDimensions = function () {
		syncNavigatorRectangleDimensions();
	}

	this.syncNavigatorRectangleToViewport = function (currentCenterPt) {
		syncNavigatorRectangleToViewport(currentCenterPt);
	}
	
	this.setViewport = function (navVwprt) {
		navViewport = navVwprt;
		navViewportIDStr = navViewport.getViewportID().toString();
		self.setImage(navViewport.getImagePath());
	}



	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
	//::::::::::::::::::::::::::::::::::: CORE FUNCTIONS ::::::::::::::::::::::::::::::::::::::
	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::

	this.validateNavigatorGlobals = function () {
		if (getInitialized()) {
			validateNavigatorGlobals();
		} else {
			validateNavigatorGlobalsInterval = window.setInterval(validateNavigatorGlobals, 300);
		}
	}

	function validateNavigatorGlobals () {
		// Ensure synchronizing calls to navigator functions from viewport have access to navigator
		// internal global variables.  First clear any interval used to call this function after initialization.
		if (getInitialized()) {
			if (validateNavigatorGlobalsInterval) {
				window.clearInterval(validateNavigatorGlobalsInterval);
				validateNavigatorGlobalsInterval = null;
			}
			if (!nD || !ndS || !nB || !nbS || !niC || !nicS || !nI || !nR || !nrS) {
				nD = Z.NavigatorDisplay;
				ndS = nD.style;
				nB = Z.NavigatorDisplay.firstChild; // Background.
				nbS = nB.style
				niC = Z.NavigatorDisplay.childNodes[1]; // Image container.
				nicS = niC.style
				nI = Z.NavigatorDisplay.childNodes[1].firstChild; // Thumbnail.
				nR = Z.NavigatorDisplay.childNodes[2]; // Navigation rectangle
				nrS = nR.style;
			}
		}
	}

	// DEV NOTE: dual setSizeAndPosition functions below are workaround for undefined error on load (IE8).
	this.setSizeAndPosition = function (width, height, left, top, fit, niW, niH) {
		setSizeAndPosition(width, height, left, top, fit, niW, niH);
	}
	
	function setSizeAndPosition (width, height, left, top, fit, niW, niH) {
		if (!fit) { fit = navFit; }
		if (typeof width === 'undefined' || width === null) { width = Z.navigatorW; }
		if (typeof height === 'undefined' || height === null) { height = Z.navigatorH; }
		if (typeof left === 'undefined' || left === null) { left = 0; }
		if (typeof top === 'undefined' || top === null) { top = 0; }

		if (!nD) { nD = Z.NavigatorDisplay; }
		if (!ndS) { ndS = nD.style; }

		// Set navigator image var explicitly in case image is being reset using setImage function to ensure thumbnail size is reset.
		nI = nD.childNodes[1].firstChild;
		
		// DEV NOTE: Next two lines are workaround for IE11 issue getting correct navigator image dimensions.
		// See comment on this line in calling function initializeNavigator: Z.ViewerDisplay.appendChild(Z.NavigatorDisplay);
		if (nI.width == 0 && niW !== 'undefined' && niW !== null) { nI.width = niW; }
		if (nI.height == 0 && niH !== 'undefined' && niH !== null) { nI.height = niH; }		

		if (nD && ndS && nI) {
			// If fitting navigator to aspect ratio of image or viewer calculate and apply aspect ratio to reset navigator 
			// dimensions while constraining it within width and height parameters as bounding maximum values.
			if (fit) {
				var navAspect = 1;
				var targetAspect = 1;
				if (fit == 0) {
					targetAspect = Z.viewerW / Z.viewerH;
				} else {
					targetAspect = nI.width / nI.height;
				}
				if (navAspect > 1) {
					height = width;
					height /= targetAspect;
				} else {
					width = height;
					width *= targetAspect;
				}
			}

			// Size navigator.
			ndS.width = width + 'px';
			ndS.height = height + 'px';

			// Set navigator position.
			ndS.left = left + 'px';
			ndS.top = top + 'px';

			drawLayout(width, height);
		}
	}

	function drawLayout (width, height) {
		if (!nI) { nI = Z.NavigatorDisplay.childNodes[1].firstChild; } // Thumbnail image.
		if (nI && nI.width != 0 && nI.height != 0) {		
			if (!nbS) { nbS = Z.NavigatorDisplay.firstChild.style; } // Background.
			if (!nicS) { nicS = Z.NavigatorDisplay.childNodes[1].style; } // Image container.
			if (nbS && nicS) {
				nbS.width = width + 'px';
				nbS.height = height + 'px';
				setSizeNavigatorImage(width, height);
				nicS.width = nI.width + 'px';
				nicS.height = nI.height + 'px';
				nicS.left = ((width - nI.width) / 2) + 'px';
				nicS.top = ((height - nI.height) / 2) + 'px';
				syncToViewport();
			}
		} else {
			var drawLayoutTimer = window.setTimeout( function () { drawLayout(width, height); }, 100);
		}
	}

	function setSizeNavigatorImage (navW, navH) {
		if (!nI) { nI = Z.NavigatorDisplay.childNodes[1].firstChild; } // Thumbnail image.
		if (nI) {
			var navImgW = nI.width;
			var navImgH = nI.height;
			var imageAspectRatio = navImgW / navImgH;
			var scaleW = navW / navImgW;
			var scaleH = navH / navImgH;
			if (scaleW <= scaleH) {
				navImgW = navW;
				navImgH = navW / imageAspectRatio;
				navImageT = ((navH - navImgH * (navW / navImgW)) / 2);
			} else if (scaleH < scaleW) {
				navImgH = navH;
				navImgW = navH * imageAspectRatio;
				navImageL = ((navW - navImgW * (navH / navImgH)) / 2);
			}
			nI.width = navImgW;
			nI.height = navImgH;
		}
	}

	function visibility (visible) {
		if (!ndS) { ndS = Z.NavigatorDisplay.style; }
		if (ndS) {
			if (visible) {
				ndS.display = 'inline-block';
			} else {
				ndS.display = 'none';
			}
		}
	}

	function syncToViewport () {
		// Set navigator rectangle size and position.
		if (navViewport && navViewport.getInitialized()) {
			syncNavigatorRectangleDimensions();
			var currentCenterPt = navViewport.calculateCurrentCenterCoordinates();
			syncNavigatorRectangleToViewport(currentCenterPt);
		}
	}

	function syncNavigatorRectangleDimensions () {
		if (nI && nrS) {
			var scaleW = nI.width / Z.imageW;
			var scaleH = nI.height / Z.imageH;
			var currentZ = navViewport.getZoom();
			var vpScaledW = Z.viewerW * scaleW / currentZ;
			var vpScaledH = Z.viewerH * scaleH / currentZ;
			nrS.width = vpScaledW + 'px';
			nrS.height = vpScaledH + 'px';
		}
	}

	function syncNavigatorRectangleToViewport (vpImgCtrPt) {
		// Convert image pixel coordinates at viewport display center to navigator
		// pixel coordinates to position top left of navigator rectangle.
		if (nI && nrS && nicS) {
			if (typeof vpImgCtrPt === 'undefined' || vpImgCtrPt === null || (vpImgCtrPt.x == 0 && vpImgCtrPt.y == 0)) {
				var vpImgCtrPt = new Z.Utils.Point(Z.imageX, Z.imageY);
			}
			if (typeof z === 'undefined' || z === null) { z = Z.imageZ; }
			var r = Z.imageR;
			if (r < 0) { r += 360; } // Ensure positive values.

			// Convert coordinates from image pixels to thumbnail pixels.
			var tW = parseFloat(nI.width);
			var tH = parseFloat(nI.height);
			var scaleW = tW / Z.imageW;
			var scaleH = tH / Z.imageH;
			var tX = vpImgCtrPt.x * scaleW;
			var tY = vpImgCtrPt.y * scaleH;

			// Translate coordinates to center axis perspective and rotate.
			var tcX = tX - tW / 2;
			var tcY = tY - tH / 2;
			var rcPt = Z.Utils.rotatePoint(tcX, tcY, -r);

			// Adjust new rectangle position for rectangle and navigator offsets.
			var rL = rcPt.x - parseFloat(nrS.width) / 2;
			var rT = rcPt.y - parseFloat(nrS.height) / 2;
			var ncX = parseFloat(ndS.width) / 2;
			var ncY = parseFloat(ndS.height) / 2;
			var rnL = ncX + rL;
			var rnT = ncY + rT - 1;

			// Apply new thumbnail rectangle coordinates to navigator display.
			nrS.left = rnL + 'px';
			nrS.top = rnT + 'px';
		}
	}

	function syncViewportToNavigatorRectangle () {
		// Convert navigator pixel coordinates at top left of navigator rectangle to image
		// pixel coordinates at viewport display center and pass to viewport to position view.
		if (nI && nrS && nicS) {
			if (typeof z === 'undefined' || z === null) { z = Z.imageZ; }
			var r = Z.imageR;
			if (r < 0) { r += 360; } // Ensure positive values.

			// Get new coordinates from navigator rectangle.
			var rnL = parseFloat(nrS.left);
			var rnT = parseFloat(nrS.top);

			// Adjust new rectangle position for rectangle and navigator offsets.
			var ncX = parseFloat(ndS.width) / 2;
			var ncY = parseFloat(ndS.height) / 2;
			var rL = rnL - ncX;
			var rT = rnT - ncY;
			var rcX = rL + parseFloat(nrS.width) / 2;
			var rcY = rT + parseFloat(nrS.height) / 2;

			// Translate coordinates to center axis perspective and rotate.
			var tcPt = Z.Utils.rotatePoint(rcX, rcY, r);
			var tW = parseFloat(nI.width);
			var tH = parseFloat(nI.height);
			var tX = tcPt.x + tW / 2;
			var tY = tcPt.y + tH / 2;

			// Convert coordinates from thumbnail pixels to image pixels.
			var scaleW = tW / Z.imageW;
			var scaleH = tH / Z.imageH;
			var newVPImgCtrX = tX / scaleW;
			var newVPImgCtrY = tY / scaleW;

			// Apply new image pixel coordinates to viewport display.
			var newVPImgCtrPt = new Z.Utils.Point(newVPImgCtrX, newVPImgCtrY);
			navViewport.syncViewportToNavigator(newVPImgCtrPt);
		}
	}

	function navigatorImageLoadingFailed () {
		Z.Utils.showMessage(Z.Utils.getResource('ERROR_NAVIGATORIMAGEPATHINVALID'));
	}



	//:::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
	//::::::::::::::::::::::::::::::::: EVENT FUNCTIONS ::::::::::::::::::::::::::::::
	//:::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::

	function navigatorMouseDownHandler (event) {
		if (Z.interactivityOff) { return; }
		navViewport.zoomAndPanAllStop(false, true);
		if (Z.maskingSelection && Z.maskClearOnUserAction) { navViewport.clearMask(); }
		if (nD && nR && nrS) {
			var event = Z.Utils.event(event);
			nR.mouseXPrior = event.clientX;
			nR.mouseYPrior = event.clientY;
			dragPtStart = new Z.Utils.Point(event.clientX, event.clientY);
			Z.Utils.addEventListener(nD, 'mousemove', navigatorMouseMoveHandler);
			Z.Utils.addEventListener(nD, 'mouseup', navigatorMouseUpHandler);
			Z.Utils.addEventListener(document, 'mouseup', navigatorMouseUpHandler);
		}
	}

	function navigatorMouseMoveHandler (event) {
		if (Z.interactivityOff) { return; }
		if (nR && nrS) {
			var x = parseFloat(nrS.left);
			var y = parseFloat(nrS.top);
			nrS.left = x + (event.clientX - nR.mouseXPrior) + 'px';
			nrS.top = y + (event.clientY - nR.mouseYPrior) + 'px';
			nR.mouseXPrior = event.clientX;
			nR.mouseYPrior = event.clientY;
			syncViewportToNavigatorRectangle();
			return false;
		}
	}

	function navigatorMouseUpHandler (event) {
		if (Z.interactivityOff) { return; }
		if (nD && nR && nrS) {
			document.mousemove = null;
			document.mouseup = null;
			Z.Utils.removeEventListener(nD, 'mousemove', navigatorMouseMoveHandler);
			Z.Utils.removeEventListener(nD, 'mouseup', navigatorMouseUpHandler);
			Z.Utils.removeEventListener(document, 'mouseup', navigatorMouseUpHandler);
			var event = Z.Utils.event(event);
			var dragPtEnd = new Z.Utils.Point(event.clientX, event.clientY);
			var dragDist = Z.Utils.calculatePointsDistance(dragPtStart.x, dragPtStart.y, dragPtEnd.x, dragPtEnd.y);
			if (dragDist < 4) {
				var navDispOffsets = Z.Utils.getElementPosition(Z.NavigatorDisplay);
				nrS.left = event.clientX - navDispOffsets.x - (parseFloat(nrS.width) / 2) + 'px';
				nrS.top = event.clientY - navDispOffsets.y - (parseFloat(nrS.height) / 2) + 'px';
			}
			syncViewportToNavigatorRectangle();
			navViewport.updateView();
		}
	}

	function navigatorTouchStartHandler (event) {
		if (Z.interactivityOff) { return; }
		event.preventDefault(); // Prevent copy selection.
		if (nD && nR && nrS) {
			var touch = Z.Utils.getFirstTouch(event);
			if (touch) {
				var target = touch.target;
				var mPt = new Z.Utils.Point(touch.pageX, touch.pageY);
				dragPtStart = new Z.Utils.Point(mPt.x, mPt.y);
				nR.mouseXPrior = mPt.x;
				nR.mouseYPrior = mPt.y;
			}
		}
	}

	function navigatorTouchMoveHandler (event) {
		if (Z.interactivityOff) { return; }
		event.preventDefault(); // Prevent page dragging.
		if (!Z.mousePan) { return; }  // Disallow mouse panning if parameter false.

		if (nR && nrS) {
			var touch = Z.Utils.getFirstTouch(event);
			if (touch) {
				var target = touch.target;
				var mPt = new Z.Utils.Point(touch.pageX, touch.pageY);
				var x = parseFloat(nrS.left);
				var y = parseFloat(nrS.top);
				nrS.left = x + (mPt.x - nR.mouseXPrior) + 'px';
				nrS.top = y + (mPt.y - nR.mouseYPrior) + 'px';
				nR.mouseXPrior = mPt.x;
				nR.mouseYPrior = mPt.y;
				syncViewportToNavigatorRectangle();
				return false;
			}
		}

		return false;
	}

	function navigatorTouchEndHandler (event) {
		if (Z.interactivityOff) { return; }
		if (nD && nR && nrS) {
			var touch = Z.Utils.getFirstTouch(event);
			if (touch) {
				var target = touch.target;
				var mPt = new Z.Utils.Point(touch.pageX, touch.pageY);
				var dragPtEnd = new Z.Utils.Point(mPt.x, mPt.y);
				var dragDist = Z.Utils.calculatePointsDistance(dragPtStart.x, dragPtStart.y, dragPtEnd.x, dragPtEnd.y);
				var clickThreshold = (!Z.mobileDevice) ? 3 : 6;
				if (dragDist < clickThreshold) {
					var navDispOffsets = Z.Utils.getElementPosition(Z.NavigatorDisplay);
					nrS.left = mPt.x - navDispOffsets.x - (parseFloat(nrS.width) / 2) + 'px';
					nrS.top = mPt.y - navDispOffsets.y - (parseFloat(nrS.height) / 2) + 'px';
				}
			}
			syncViewportToNavigatorRectangle();
			navViewport.updateView();
		}
	}

	function navigatorTouchCancelHandler (event) {
		if (Z.interactivityOff) { return; }
		if (nD && nR && nrS) {
			var touch = Z.Utils.getFirstTouch(event);
			if (touch) {
				var target = touch.target;
				var mPt = new Z.Utils.Point(touch.pageX, touch.pageY);
				var dragPtEnd = new Z.Utils.Point(mPt.x, mPt.y);
				var dragDist = Z.Utils.calculatePointsDistance(dragPtStart.x, dragPtStart.y, dragPtEnd.x, dragPtEnd.y);
				var clickThreshold = (!Z.mobileDevice) ? 3 : 6;
				if (dragDist < clickThreshold) {
					var navDispOffsets = Z.Utils.getElementPosition(Z.NavigatorDisplay);
					nrS.left = mPt.x - navDispOffsets.x - (parseFloat(nrS.width) / 2) + 'px';
					nrS.top = mPt.y - navDispOffsets.y - (parseFloat(nrS.height) / 2) + 'px';
				}
			}
			syncViewportToNavigatorRectangle();
			navViewport.updateView();
		}
	}
};



//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
//::::::::::::::::::::::::::::: NETCONNECTOR FUNCTIONS ::::::::::::::::::::::::::::::::
//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::

Z.NetConnector = function () {
	var errorDuration = parseInt(Z.Utils.getResource('ERROR_MESSAGEDURATION'), 10);
	var errorDurationMedium = parseInt(Z.Utils.getResource('ERROR_MESSAGEDURATIONMEDIUM'), 10);
	var imagesLoading = 0;
	var IMAGES_LOADING_MAX = parseInt(Z.Utils.getResource('DEFAULT_IMAGESLOADINGMAX'), 10);
	var IMAGE_LOAD_TIMEOUT = parseFloat(Z.Utils.getResource('DEFAULT_IMAGELOADTIMEOUT'));

	this.loadXML = function (xmlPath, vpID) {
		if (typeof vpID === "undefined" || vpID === null) {
			makeNetRequest(xmlPath, receiveResponse, null);
		} else {
			makeNetRequest(xmlPath, function(xhr) { receiveResponse(xhr, vpID); }, null);
		}
	}

	this.loadJSON = function (jsonPath) {
		makeNetRequest(jsonPath, receiveResponse, null);
	}
	
	this.loadByteRange = function (filePath, rangeStart, rangeEnd, contentType, tile, chunkID) {
		var rangeData = new Z.Utils.Range(rangeStart, rangeEnd);
		makeNetRequest(filePath, receiveResponse, rangeData, contentType, tile, chunkID);
	}

	this.loadImageByteRange = function (filePath, contentType, tile) {
		var imagePath = filePath.substring(0, filePath.indexOf('?'));
		var rangeStart = parseFloat(filePath.substring(filePath.indexOf('?') + 1, filePath.indexOf(',')));
		var rangeLength = parseFloat(filePath.substring(filePath.indexOf(',') + 1, filePath.length));
		var rangeEnd = rangeStart + rangeLength;
		var rangeData = new Z.Utils.Range(rangeStart, rangeEnd);
		makeNetRequest(imagePath, receiveResponse, rangeData, contentType, tile);
	}

	function makeNetRequest (url, callback, data, contentType, tile, chunkN) {
		var netRequest = createXMLHttpRequest();
		if (netRequest) {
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
					if (Z.tileSource == 'ZoomifyImageFile') {
						// Cache proofing applied here on all byterange requests for header and chunks but not tiles. This approach
						// supports consistency and avoids duplicate applications. These are non-XML, non-posting, non-PFF requests.
						// Note that byte range start and end values are in imagePath until function loadImageByteRange parses them
						// and passes them to this function as data parameter, leaving url parameter clean for cache proofing.
						if (contentType != 'tile') { url = Z.Utils.cacheProofPath(url); }
												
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
				}
				
			} catch (e) {
				netRequestErrorHandler(e, url, contentType);
				netRequest.onreadystatechange = netRequest = null;
				// if (isAsync) { callback(); } // Debug option.
			}
		} else {
			Z.Utils.showMessage(Z.Utils.getResource('ERROR_XMLHTTPREQUESTUNSUPPORTED'));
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
	
	// This error handler is applied within the function makeNetRequest in two ways for two different purposes:
	// first, as an onerror method which handles errors in the response to file requests, and second in the outer
	// try/catch statement, which handles errors in the creation of the netRequest calls themselves. Additional error 
	// handling occurs in the function receiveResponse, where 404 and other server responses are handled.
	function netRequestErrorHandler (e, url, contentType) {
		if (Z.localUse == true && (Z.browser == Z.browsers.CHROME  || Z.browser == Z.browsers.OPERA || (Z.browser == Z.browsers.IE && Z.browserVersion == 11) || (Z.browser == Z.browsers.SAFARI && Z.browserVersion >= 7))) {
			Z.Utils.showMessage(Z.Utils.getResource('ERROR_UNSUPPORTEDLOCALVIEWING-BROWSER'), true);
		} else if (Z.localUse == true && Z.tileSource == 'ZoomifyImageFile') { 
			Z.Utils.showMessage(Z.Utils.getResource('ERROR_UNSUPPORTEDLOCALVIEWING-FORMAT-ZIF'), true);
		} else if (Z.localUse == true && Z.tileSource == 'ZoomifyPFFFile') {
			Z.Utils.showMessage(Z.Utils.getResource('ERROR_UNSUPPORTEDLOCALVIEWING-FORMAT-PFF'), true);
		} else if (url.toLowerCase().indexOf('.zif') != -1) {
			Z.Utils.showMessage(Z.Utils.getResource('ERROR_MAKINGNETWORKREQUEST-ZIFBYTERANGE') + contentType + '.', false, errorDurationMedium, 'center');
		} else if (url.indexOf('ImageProperties.xml') != -1) {
			Z.Utils.showMessage(Z.Utils.getResource('ERROR_MAKINGNETWORKREQUEST-IMAGEXML'), true, null, 'left');
		} else if (url.toLowerCase().indexOf('.pff') != -1) {
			Z.Utils.showMessage(Z.Utils.getResource('ERROR_MAKINGNETWORKREQUEST-IMAGEHEADER'), false, errorDurationMedium, 'center');
		} else if (url.toLowerCase().indexOf('reply_data') != -1) {
			Z.Utils.showMessage(Z.Utils.getResource('ERROR_MAKINGNETWORKREQUEST-IMAGEOFFSET'), false, errorDurationMedium, 'center');
		} else if (url.indexOf(Z.Utils.getResource('DEFAULT_SKINXMLFILE')) != -1) {
			Z.Utils.showMessage(Z.Utils.getResource('ERROR_MAKINGNETWORKREQUEST-TOOLBARSKINSXML'), true, null, 'left');
		} else {
			Z.Utils.showMessage(Z.Utils.getResource('ERROR_MAKINGNETWORKREQUEST'), false, errorDuration, 'center');
		}
	}

	// DEV NOTE: The conditionals in the clause below for the xhr.status values of 200/0/206 are timing dependent and therefore not optimal. They are necessary because
	// the onerror function assigned to the XMLHttpRequest in the function makeNetRequest above will fire on a failure at the network level, not the application level. A 404 
	// file not found error is a valid network response so the test must occur here in the onreadystatechange handler. However, here, the url for the request is not known.  
	// Note that the onerror can fire in Firefox for a local attemp with a 404 response. Note also that debugger consoles will show the requested url with a 404 response due 
	// to privledged access. Future implementation may include a wrapper for the XMLHttpRequest request object that records the url.
	function receiveResponse (xhr, vpID) {
		if (!xhr) {
			Z.Utils.showMessage(Z.Utils.getResource('ERROR_NETWORKSECURITY'), false, errorDuration, 'center');
		} else if (xhr.status !== 200 && xhr.status !== 0 && xhr.status !== 206) {
			var status = xhr.status;
			var statusText = (status == 404) ? 'Not Found' : xhr.statusText;
			if (Z.Toolbar && !Z.Toolbar.getInitialized()) {
				Z.Utils.showMessage(Z.Utils.getResource('ERROR_MAKINGNETWORKREQUEST-TOOLBARSKINSXML'), true, null, 'left');
			} else if (Z.tileSource == 'ZoomifyImageFile') {
				Z.Utils.showMessage(Z.Utils.getResource('ERROR_NETWORKSTATUSRANGEREQUESTS') + status + ' - ' + statusText, true, null, 'left');
			} else {
				Z.Utils.showMessage(Z.Utils.getResource('ERROR_NETWORKSTATUS') + status + ' - ' + statusText, false, errorDuration, 'center');
			}
			
		} else {		
			var doc = null;			
			 
			if (xhr.response && xhr.zType && Z.tileSource == 'ZoomifyImageFile') {
				validateBytes(xhr, vpID);
			} else if (xhr.responseXML && xhr.responseXML.documentElement) {
				doc = xhr.responseXML;
				validateXML(doc, vpID);
			}
		}
	}

	function validateBytes (xhr, vpID) {
		if (Z.Viewport) {
			var data = new Z.Utils.createUint8Array(xhr.response, 0);			
			if (xhr.zType == 'header') {
				if (typeof vpID === "undefined" || vpID === null) {
					Z.Viewport.parseZIFHeader(data);
				}			
			} else if (xhr.zType == 'offset') {
				if (typeof vpID === "undefined" || vpID === null) {
					Z.Viewport.parseZIFOffsetChunk(data, xhr.zChunkNumber);
				}
			} else if (xhr.zType == 'byteCount') {
				if (typeof vpID === "undefined" || vpID === null) {
					Z.Viewport.parseZIFByteCountChunk(data, xhr.zChunkNumber);
				}
			} else if (xhr.zType.substring(0,5) == 'image') {
				imagesLoading--;
				Z.Viewport.parseZIFImage(data, xhr.zTile, xhr.zType);
			} else if (xhr.zType == 'navigator') {
				if (typeof vpID === "undefined" || vpID === null) {
					Z.viewportCurrent.parseZIFImage(data, xhr.zTile, xhr.zType);
				}
			} else {
				Z.Utils.showMessage(Z.Utils.getResource('ERROR_MAKINGNETWORKREQUEST-ZIFBYTES'), false, errorDurationMedium, 'center');
			}
		}
	}
	
	function validateJSON (jsonText, vpID) {
		try {
			Z.annotationJSONObject = JSON.parse(jsonText);
			var xmlText = Z.Utils.jsonConvertObjectToXMLText(Z.annotationJSONObject);
			var xmlDoc = Z.Utils.xmlConvertTextToDoc(xmlText);
			if (typeof vpID === "undefined" || vpID === null) {
				if (Z.Viewport) { Z.Viewport.parseAnnotationsXML(xmlDoc); }
			}
		} catch (e) {
			Z.Utils.showMessage(e.name + Z.Utils.getResource('ERROR_PARSINGANNOTATIONSJSONFILE') + e.message);
		}	
	}	

	function validateXML (xmlDoc, vpID) {
		if (xmlDoc && xmlDoc.documentElement) {
			var rootName = xmlDoc.documentElement.tagName;
			if (rootName == 'COPYRIGHT') {
				// Get text for copyright display.
				var cStatementText = xmlDoc.documentElement.getAttribute('STATEMENTTEXT');
				var cDeclinedText = xmlDoc.documentElement.getAttribute('DECLINEDTEXT');
				if (Z.Utils.stringValidate(cStatementText)) {
					Z.Utils.showCopyright(cStatementText, cDeclinedText);
				} else {
					Z.Utils.showMessage(Z.Utils.getResource('ERROR_IMAGEXMLINVALID'), true);
				}
			} else if ((rootName == 'IMAGE_PROPERTIES') || (rootName == 'ZIFHEADER') || (rootName == 'PFFHEADER')) {
				// Pass received image properties XML from file, folder, or other tilesource back to Viewer to reenter image loading process.
				if ((Z.tileSource == 'ZoomifyImageFile') || (Z.tileSource == 'ZoomifyImageFolder') || (Z.tileSource == 'ZoomifyPFFFile') || (Z.tileSource == 'ImageServer')) {
					if (Z.Viewport) { Z.Viewport.parseImageXML(xmlDoc); }

					// Debug option: Offset a viewport's position relative to others see it more easily.
					//if (vpID == 0) { Z.Viewport0.setSizeAndPosition(900, 550, 150, 0); }
				}
			} else if (rootName == 'SKINDATA') {
				// Pass received chunk offset data back to Viewer to reenter tile loading process.
				if (Z.Toolbar) { Z.Toolbar.parseSkinXML(xmlDoc); }
			} else if (rootName == 'SLIDEDATA') {
				// Pass received slides XML back to Viewer to reenter slide loading process.
				if (Z.Viewport) { Z.Viewport.parseSlidesXML(xmlDoc); }
			} else {
				Z.Utils.showMessage(Z.Utils.getResource('ERROR_XMLINVALID'), true);
			}
		} else {
			Z.Utils.showMessage(Z.Utils.getResource('ERROR_XMLDOCINVALID'), true);
		}
	}

	this.loadImage = function (src, callback, contentType, tile) {
		if (imagesLoading < IMAGES_LOADING_MAX) {
			imagesLoading++;
			if (Z.tileSource == 'ZoomifyImageFile' && ((typeof tile !== 'undefined' && tile !== null) || contentType == 'navigator')) {
				this.loadImageByteRange(src, contentType, tile);
			} else {
				var func = Z.Utils.createCallback(null, onComplete, callback);
				var imageNetRequest = new ImageNetRequest(src, func, contentType);
				imageNetRequest.start();
			}
			return true;			
		} else {
			return false;
		}
	}

	function onComplete (callback, src, img) {
		imagesLoading--;
		if (typeof callback === 'function') {
			try {
				callback(img);
			} catch (e) {
				Z.Utils.showMessage(e.name + Z.Utils.getResource('ERROR_EXECUTINGCALLBACK') + src + ' ' + e.message, true);
			}
		}
	}

	function ImageNetRequest (src, callback, contentType) {
		var image = null;
		var timeout = null;
		this.start = function () {
			image = new Image();
			var successFunction = function () { complete(true); };
			var errorFunction = function () { complete(false); };

			var timeoutFunc = function () {
				// Debug option: Append source data to error message below: + ': ' + src);			
				console.log(Z.Utils.getResource('ERROR_IMAGEREQUESTTIMEDOUT')); // Options for showMessage:, false, errorDurationMedium, 'center');
				complete(false);
				
				Z.Viewport.validateView('imageRequestTimeout', contentType + ' timeout: ' + src);
			};

			image.onload = successFunction;
			image.onabort = errorFunction;
			image.onerror = errorFunction;
			timeout = window.setTimeout(timeoutFunc, IMAGE_LOAD_TIMEOUT);
			image.src = src;
		};

		function complete (result) {
			image.onload = null;
			image.onabort = null;
			image.onerror = null;
			if (timeout) { window.clearTimeout(timeout); }
			window.setTimeout(function () { callback(src, result ? image : null); }, 1);
		};
	}
};



//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
//:::::::::::::::::::::::::::::::::::: UTILITY FUNCTIONS :::::::::::::::::::::::::::::::::::
//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::

Z.Utils = {

	addCrossBrowserMethods : function () {
		// Meta methods are used to ensure consistent functional support.  Specific browser
		// differences are managed within each event handler.
		if (document.addEventListener) {
			// Methods required for missing W3C DOM functionality

			this.disableTextInteraction = function (tN) {
				if (tN) {
					var tnS = tN.parentNode.style;
					if (tnS) {
						tN.parentNode.unselectable = 'on'; // For IE and Opera
						tnS.userSelect = 'none';
						tnS.MozUserSelect = 'none';
						tnS.webkitUserSelect = 'none';
						tnS.webkitTouchCallout = 'none';
						tnS.webkitTapHighlightColor = 'transparent';
					}
				}
			};

			this.renderQuality = function (image, quality) {
				if (quality) {
					var rndrQuality = (quality == 'high') ? 'optimizeQuality' : 'optimizeSpeed';
					image.style.setProperty ('image-rendering', rndrQuality, null);
				}
			};

			this.setOpacity = function (element, value, altColor) {
				if (Z.alphaSupported) {
					element.style.opacity=value;
				} else if (altColor) {
					element.style.backgroundColor = altColor;
				}
			};

		} else if (document.attachEvent) {
			// Methods required for missing Internet Explore functionality

			this.disableTextInteraction = function (tN) {
				if (tN) {
					tN.parentNode.unselectable = 'on';
					tN.parentNode.onselectstart = function () { return false; };
				}
			};

			this.renderQuality = function (image, quality) {
				if (quality) {
					var rndrQuality = (quality == 'high') ? 'bicubic' : 'nearest-neighbor';
					image.style.msInterpolationMode = rndrQuality;
				}
			};

			this.setOpacity = function (element, value, altColor) {
				if (Z.alphaSupported) {
					value *= 100; // IE uses range of 1 to 100 rather than 0.1 to 1.
					element.style.zoom = 1; // Workaround to enable alpha support for elements not positioned.
					element.style.filter = 'progid:DXImageTransform.Microsoft.Alpha(Opacity=' + value + ')'; // IE8
					element.style.filter = 'alpha(opacity=' + value + ')'; // IE7, 6

					// Next line is workaround for IE problem with overwriting right and bottom borders of div where
					// overflow is set to 'hidden' but content's filter is set to value=100 in the two filter lines above.
					if (value == 100) { element.style.filter = ''; }

				} else if (altColor) {
					element.style.backgroundColor = altColor;
				}
			};
		}
	},

	addCrossBrowserEvents : function () {
		// Meta events model is used only to ensure consistent event listener methods.
		// Specific browser differences are managed within each event handler.
		if (document.addEventListener) {
			// W3C DOM 2 Events model

			this.addEventListener = function (target, eventName, handler) {
				if (target) {
					if (eventName == 'mousewheel') { target.addEventListener('DOMMouseScroll', handler, false); }
					target.addEventListener(eventName, handler, false);
				}
			};

			this.removeEventListener = function (target, eventName, handler) {
				if (target) {
					if (eventName == 'mousewheel') { target.removeEventListener('DOMMouseScroll', handler, false); }
					target.removeEventListener(eventName, handler, false);
				}
			};

			this.event = function (event) {
				return event;
			};

			this.target =  function (event) {
				return event.target;
			};

			this.relatedTarget = function (event) {
				return event.relatedTarget;
			};

			this.isRightMouseButton = function (event) {
				var rightButton = false;
				if (event.which == 2 || event.which == 3) { rightButton = true; }
				return rightButton;
			};

			this.preventDefault = function (event) {
				event.preventDefault();
			};

			this.stopPropagation = function (event) {
				event.stopPropagation();
			};

		} else if (document.attachEvent) {
			// Internet Explorer Events model

			this.addEventListener = function (target, eventName, handler) {
				if (this._findListener(target, eventName, handler) != -1) return; // Prevent redundant listeners (DOM 2).
				var handler2 = function () {
					// IE version-specific listener (method of target, event object global)
					var event = window.event;
					if (Function.prototype.call) {
						handler.call(target, event);
					} else {
						target._currentListener = handler;
						target._currentListener(event)
						target._currentListener = null;
					}
				};
				target.attachEvent('on' + eventName, handler2);
				// Object supports cleanup
				var listenerRecord = {
					target: target,
					eventName: eventName,
					handler: handler,
					handler2: handler2
				};
				var targetDoc = target.document || target; // Get window object reference containing target.
				var targetWin = targetDoc.parentWindow;
				var listenerId = 'l' + this._listenerCounter++; // Create unique ID
				if (!targetWin._allListeners) { targetWin._allListeners = {}; } // Record listener in window object.
				targetWin._allListeners[listenerId] = listenerRecord;
				if (!target._listeners) { target._listeners = [];} // Record listener ID in target.
				target._listeners[target._listeners.length] = listenerId;
				if (!targetWin._unloadListenerAdded) {
					targetWin._unloadListenerAdded = true;
					targetWin.attachEvent('onunload', this._removeAllListeners); // Ensure listener cleanup on unload.
				}
			};

			this.removeEventListener = function (target, eventName, handler) {
				if (target) {
					var listenerIndex = this._findListener(target, eventName, handler); // Verify listener added to target.
					if (listenerIndex == -1) { return; }
					var targetDoc = target.document || target; // Get window object reference containing target.
					var targetWin = targetDoc.parentWindow;
					var listenerId = target._listeners[listenerIndex]; // Get listener in window object.
					var listenerRecord = targetWin._allListeners[listenerId];
					target.detachEvent('on' + eventName, listenerRecord.handler2); // Remove listener. Remove ID from target.
					target._listeners = Z.Utils.arraySplice(target._listeners, listenerIndex, 1);
					delete targetWin._allListeners[listenerId]; // Remove listener record from window object.
				}
			};

			this.event = function (event) {
				return window.event;
			};

			this.target =  function (event) {
				return event.srcElement;
			};

			this.relatedTarget = function (event) {
				var relTarg = null;
				if (event.type == 'mouseover') {
					relTarg = event.fromElement;
				} else if (event.type == 'mouseout') {
					relTarg = event.toElement;
				}
				return relTarg;
			};

			this.isRightMouseButton = function (event) {
				var rightButton = false;
				if (event.button == 2) { rightButton = true; }
				return rightButton;
			};

			this.preventDefault = function (event) {
				if (event) { event.returnValue = false; }
			};

			this.stopPropagation = function (event) {
				event.cancelBubble = true;
			};

			this._findListener = function (target, eventName, handler) {
				var listeners = target._listeners; // Get array of listener IDs added to target.
				if (!listeners) { return -1; }
				var targetDoc = target.document || target; // Get window object reference containing target.
				var targetWin = targetDoc.parentWindow;
				for (var i = listeners.length - 1; i >= 0; i--) {
					// Find listener (backward search for faster onunload).
					var listenerId = listeners[i]; // Get listener's ID from target.
					var listenerRecord = targetWin._allListeners[listenerId]; // Get listener record from window object.
					// Compare eventName and handler with the retrieved record.
					if (listenerRecord && listenerRecord.eventName == eventName && listenerRecord.handler == handler) { return i; }
				}
				return -1;
			};

			this._removeAllListeners = function () {
				var targetWin = this;
				for (id in targetWin._allListeners) {
					var listenerRecord = targetWin._allListeners[id];
					listenerRecord.target.detachEvent('on' + listenerRecord.eventName, listenerRecord.handler2);
					delete targetWin._allListeners[id];
				}
			};

			this._listenerCounter = 0;
		}
	},

	declareGlobals : function () {
		// IMAGE & SKIN
		Z.pageContainerID = null;
		Z.imagePath = null;
		Z.skinPath = null;
		Z.skinMode = null;
		Z.parameters = null;
		Z.cacheProofCounter = 0;

		// PAGE & BROWSER
		Z.browsers = null;
		Z.browser = null;
		Z.browserVersion = null;
		Z.scaleThreshold = null;
		Z.canvasSupported = null;
		Z.cssTransformsSupported = null;
		Z.cssTransformProperty = null;
		Z.cssTransformNoUnits = null;
		Z.alphaSupported = null;
		Z.renderQuality = null;
		Z.rotationSupported = null;
		Z.fullScreenSupported = null;
		Z.arrayMapSupported = null;
		Z.arraySpliceSupported = null;
		Z.float32ArraySupported = null;
		Z.uInt8ArraySupported = null
		Z.xmlHttpRequestSupport = null;
		Z.definePropertySupported = null;
		Z.responseArraySupported = null;
		Z.responseArrayPrototyped = false;
		Z.touchSupport = null;
		Z.mobileDevice = null;
		Z.localUse = null;
		Z.zifSupported = null;

		// VIEWER OPTIONS & DEFAULTS
		Z.initialX = null;
		Z.initialY = null;
		Z.initialZ = null;
		Z.initialZoom = null; // Concise version above used internally. This long version prevents error message in function setParameters.
		Z.minZ = null;
		Z.minZoom = null; // Concise version above used internally. This long version prevents error message in function setParameters.
		Z.maxZ = null;
		Z.maxZoom = null; // Concise version above used internally. This long version prevents error message in function setParameters.
		Z.zoomSpeed = null;
		Z.panSpeed = null;
		Z.smoothPan = null;
		Z.smoothPanEasing = null;
		Z.smoothPanGlide = null;
		Z.fadeInSpeed = null;
		Z.toolbarVisible = null;
		Z.toolbarAutoShowHide = null;
		Z.toolbarW = null;
		Z.toolbarH = null;
		Z.toolbarPosition = null;
		Z.navigatorVisible = null;
		Z.navigatorW = null;
		Z.navigatorWidth = null; // Concise version above used internally. This long version prevents error message in function setParameters.
		Z.navigatorH =  null;
		Z.navigatorHeight = null; // Concise version above used internally. This long version prevents error message in function setParameters.
		Z.navigatorL = null;
		Z.navigatorLeft = null; // Concise version above used internally. This long version prevents error message in function setParameters.
		Z.navigatorT = null;
		Z.navigatorTop = null; // Concise version above used internally. This long version prevents error message in function setParameters.
		Z.navigatorFit = null;
		Z.navigatorRectangleColor = null;
		Z.clickZoom = null;
		Z.doubleClickZoom = null;
		Z.doubleClickDelay = null;
		Z.clickPan = null;
		Z.clickZoomAndPanBlock = false;
		Z.mousePan = null;
		Z.keys = null;
		Z.constrainPan = null;
		Z.constrainPanStrict = null;
		Z.tooltipsVisible = null;
		Z.helpVisible = 0;
		Z.minimizeVisible = null;
		Z.sliderVisible = null;
		Z.panButtonsVisible = null;
		Z.resetVisible = null;
		Z.fullViewVisible = null;
		Z.fullScreenVisible = null;
		Z.fullPageVisible = null;
		Z.initialFullPage = null;
		Z.fullPageInitial = null; // Deprecated. Set here to enable specific error message in function setParameters.
		Z.measureVisible = false;
		Z.textColor = null;
		Z.lineColor = null;
		Z.backColor = null;
		Z.fillColor = null;
		Z.rotationVisible = null;
		Z.initialR = null;
		Z.initialRotation = null; // Concise version above used internally. This long version prevents error message in function setParameters.
		Z.progressVisible = null;
		Z.logoVisible = null;
		Z.logoLink = null;
		Z.logoLinkURL = null;
		Z.logoCustomPath = null;
		Z.canvas = null;
		Z.debug = null;
		Z.imageProperties = null;
		Z.tileW = null;
		Z.tileH = null;
		Z.tileType = 'jpg';
		Z.tilesPNG = null;  // Deprecated.  zTilesPNG now sets Z.tileType above. Set here to enable specific error message in function setParameters.
		Z.tileSource = null;
				
		// VIEWER COMPONENTS & STATE VALUES
		Z.Viewer = null;
		Z.ViewerDisplay = null;
		Z.Viewport = null;
		Z.Toolbar = null;
		Z.ToolbarDisplay = null;
		Z.ToolbarMinimized = false;
		Z.TooltipDisplay = null;
		Z.Navigator = null;
		Z.NavigatorDisplay = null;
		Z.MessageDisplay = null;
		Z.messages = null;
		Z.messageDisplayList = [];
		Z.overlayMessage = null;
		Z.imageW = null;
		Z.imageH = null;
		Z.imageCenterX = null;
		Z.imageCenterY = null;
		Z.imageX = 0;
		Z.imageY = 0;
		Z.imageZ = 0;
		Z.imageR = 0;
		Z.priorX = 0;
		Z.priorY = 0;
		Z.priorZ = 0;
		Z.priorR = 0;
		Z.preventDupCall = false;
		Z.fitZ = null;
		Z.zooming = 'stop';
		Z.panningX = 'stop';
		Z.panningY = 'stop';
		Z.fullView = false;
		Z.interactivityOff = false;
		Z.useCanvas = true;
		Z.specialStorageEnabled = null;
		Z.callbacks = [];
		Z.updateViewPercent = 0;
		Z.mouseIsDown = false;
		Z.mouseOutDownPoint = null;
		Z.viewportCurrentID = 0;
		Z.viewportCurrent = null;
	},
	
	detectBrowserFeatures : function () {	
		// Detect browser and version.
		Z.browsers = { UNKNOWN: 0, IE: 1, FIREFOX: 2, SAFARI: 3, CHROME: 4, OPERA: 5 };
		var browser = Z.browsers.UNKNOWN;
		var browserVersion = 0;
		var scaleThreshold = 10000; // Safe value set, actual value may be 1M.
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
				scaleThreshold = 10000; // Safe value set, actual value may be 100,000.
			} else if (idxSA >= 0) {
				var slash = ua.substring(0, idxSA).lastIndexOf('/');
				browser = (idxCH >= 0) ? Z.browsers.CHROME : Z.browsers.SAFARI;
				browserVersion = parseFloat(ua.substring(slash + 1, idxSA));
				scaleThreshold = 10000;
			}
			var testImage = new Image();
			if (testImage.style.getPropertyValue) { gwkRenderingMode = testImage.style.getPropertyValue ('image-rendering'); }
		} else if (app == 'Opera' && !! window.opera && Object.prototype.toString.call(window.opera) == '[object Opera]') {
			browser = Z.browsers.OPERA;
			browserVersion = parseFloat(ver);
		}

		// Detect network request support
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

		// Detect Canvas support.
		var elem = document.createElement('canvas');
		var canvasSupportPresent = !!(elem.getContext && elem.getContext('2d'));
		var canvasSuppSubpix = !((browser == Z.browsers.SAFARI && browserVersion < 4) || (browser == Z.browsers.CHROME && browserVersion < 2));
		var canvasSupported = canvasSupportPresent && canvasSuppSubpix;
		var alphaSupported = !(browser == Z.browsers.CHROME && browserVersion < 2);
		var renderQuality = (msInterpolationMode || gwkRenderingMode) ? 'high' : null;

		// Detect transform support - for rotation and non-canvas tile placement.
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
		var rotationSupported = cssTransformsSupported;

		// Detect fullscreen support - native and vendor.
		var fullScreenSupported = false;
		 if (typeof document.cancelFullScreen !== 'undefined' 
			|| typeof document.webkitCancelFullScreen !== 'undefined'
			|| typeof document.mozCancelFullScreen !== 'undefined'
			|| typeof document.oCancelFullScreen !== 'undefined'
			|| typeof document.msCancelFullScreen !== 'undefined'
			|| typeof document.msExitFullscreen !== 'undefined') {                
			fullScreenSupported = true;
		}

		// Detect array support, type, and property support.
		var arrayMapSupported = Array.prototype.map;
		var arraySpliceSupported = Array.prototype.splice;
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

		// Detect touch event support - enable touch event handlers but do not disable mouse event handlers.
		var touchSupport = (('ontouchstart' in window) || (window.DocumentTouch && document instanceof DocumentTouch) || (navigator.maxTouchPoints > 0) || (navigator.msMaxTouchPoints > 0));

		// Detect mobile device - affects pan buffer size, buttons sizes, zoom step size, label scaling step size, label control point size, and whether some errors are presented as messages in the user display are in the developer console.
		var mobileDevice = (ua.indexOf('android') > -1 || ua.indexOf('iphone') > -1 || ua.indexOf('ipad') > -1 || ua.indexOf('ipod') > -1);

		// Detect local access - alert users of Chrome/Opera/IE11 (folders) and ZIF/PFF (all browsers).
		var localUse;
		switch (window.location.protocol) {
			case 'http:':
				localUse = false;
				break;
			case 'https:':
				localUse = false;
				break;
			case 'file:':
				localUse = true;
				break;
			default:
				localUse = null;
				break;
		}

		// Detect browser use not supporting ZIF single file storage. Access not supported on IE <= v8 and Opera <= v12 and most pre-canvas browsers.
		// Numerous browsers with limited adoption not tested and functional failures will present specific errors rather than general ZIF support message.
		var zifSupported = !((Z.browser == Z.browsers.IE && Z.browserVersion < 9) || (Z.browser == Z.browsers.OPERA && Z.browserVersion < 15) || (Z.browser == Z.browsers.CHROME && Z.browserVersion < 25) && (Z.browser == Z.browsers.FIREFOX && Z.browserVersion < 20) && (Z.browser == Z.browsers.SAFARI && Z.browserVersion < 5));

		// Set global variables.
		Z.browser = browser;
		Z.browserVersion = browserVersion;
		Z.scaleThreshold = scaleThreshold;
		Z.xmlHttpRequestSupport = xmlHttpRequestSupport;
		Z.responseArraySupported = responseArraySupported;
		Z.canvasSupported = canvasSupported;
		Z.useCanvas = Z.canvasSupported;  // Can be overridden by false zCanvas parameter.
		Z.imageFiltersVisible = (!Z.useCanvas && Z.imageFiltersVisible) ? false : Z.imageFiltersVisible;
		Z.cssTransformsSupported = cssTransformsSupported;
		Z.cssTransformProperty = cssTransformProperty;
		Z.cssTransformNoUnits = cssTransformNoUnits;
		Z.alphaSupported = alphaSupported;
		Z.renderQuality = renderQuality;
		Z.rotationSupported = rotationSupported;
		Z.fullScreenSupported = fullScreenSupported;
		Z.arrayMapSupported = arrayMapSupported;
		Z.arraySpliceSupported = arraySpliceSupported;		
		Z.float32ArraySupported = float32ArraySupported;
		Z.uInt8ArraySupported = uInt8ArraySupported;
		Z.definePropertySupported = definePropertySupported;
		Z.touchSupport = touchSupport;
		Z.mobileDevice = mobileDevice;
		Z.localUse = localUse;
		Z.zifSupported = zifSupported;
	},
	
	
	
	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
	//::::::::::::::::::::: PARAMETER & RESOURCE UTILITY FUNCTIONS ::::::::::::::::::::
	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
	
	parseParameters : function (params) {
		var parsedParams = [];
		if (typeof params === 'object') {
			parsedParams = params;
		} else if (typeof params === 'string') {
			var splitParams = params.split('&');
			for (var i = 0, j = splitParams.length; i < j; i++) {
				var nameValuePair = splitParams[i];
				var sep = nameValuePair.indexOf('=');
				if (sep > 0) {
					var pName = nameValuePair.substring(0, sep)
					var pValue = nameValuePair.substring(sep + 1)
					parsedParams[pName] = pValue;
				}
			}
		}
		return parsedParams;
	},
	
	parametersToDelimitedString : function (params, delimiter) {
		var outputString = '';
		for (var pName in params) {
			outputString += pName + '=' + params[pName].toString() + delimiter;
		}
		outputString = outputString.slice(0, - 1);
		return outputString;
	},

	setParameters : function (params) {	
		var unrecognizedParamAlert = this.getResource('ERROR_UNRECOGNIZEDPARAMETERALERT');
		
		var expressParamsEnableTest = this.getResource('DEFAULT_EXPRESSPARAMETERSENABLETEST');
		var expressParamsDisableValue = this.getResource('DEFAULT_EXPRESSPARAMETERSDISABLEVALUE');
		var expressParamsDisabledAlert = this.getResource('DEFAULT_EXPRESSPARAMETERSDISABLEDALERT');
		var expressParamsEnabled = (expressParamsEnableTest != expressParamsDisableValue) ? true : false;
		if (!expressParamsEnabled) { Z.logoLinkURL = Z.Utils.getResource('UI_LOGOLINK'); }

		var proParamsEnableTest = this.getResource('DEFAULT_PROPARAMETERSENABLETEST');
		var proParamsDisableValue = this.getResource('DEFAULT_PROPARAMETERSDISABLEVALUE');
		var proParamsDisabledAlert = this.getResource('DEFAULT_PROPARAMETERSDISABLEDALERT');
		var proParamsEnabled = (proParamsEnableTest != proParamsDisableValue) ? true : false;
		
		var specialStorageEnableTest = this.getResource('DEFAULT_SPECIALSTORAGESUPPORTENABLETEST');
		var specialStorageDisableValue = this.getResource('DEFAULT_SPECIALSTORAGESUPPORTDISABLEVALUE');
		var specialStorageDisabledAlert = this.getResource('DEFAULT_SPECIALSTORAGESUPPORTDISABLEDALERT');
		Z.specialStorageEnabled = (specialStorageEnableTest != specialStorageDisableValue) ? true : false;

		var enterpriseParamsEnableTest = this.getResource('DEFAULT_ENTERPRISEPARAMETERSENABLETEST');
		var enterpriseParamsDisableValue = this.getResource('DEFAULT_ENTERPRISEPARAMETERSDISABLEVALUE');
		var enterpriseParamsDisabledAlert = this.getResource('DEFAULT_ENTERPRISEPARAMETERSDISABLEDALERT');
		var enterpriseParamsEnabled = (enterpriseParamsEnableTest != enterpriseParamsDisableValue) ? true : false;

		Z.skinPath = this.getResource('DEFAULT_SKINXMLPATH');
		Z.skinMode = this.getResource('DEFAULT_SKINMODE');

		if (!isNaN(parseFloat(this.getResource('DEFAULT_INITIALX')))) { Z.initialX = parseFloat(this.getResource('DEFAULT_INITIALX')); }
		if (!isNaN(parseFloat(this.getResource('DEFAULT_INITIALY')))) { Z.initialY = parseFloat(this.getResource('DEFAULT_INITIALY')); }
		if (!isNaN(parseFloat(this.getResource('DEFAULT_INITIALZOOM')))) { Z.initialZ = parseFloat(this.getResource('DEFAULT_INITIALZOOM')); }
		if (!isNaN(parseFloat(this.getResource('DEFAULT_MINZOOM')))) { Z.minZ = parseFloat(this.getResource('DEFAULT_MINZOOM')); }
		if (!isNaN(parseFloat(this.getResource('DEFAULT_MAXZOOM')))) { Z.maxZ = parseFloat(this.getResource('DEFAULT_MAXZOOM')); }
		if (!isNaN(parseFloat(this.getResource('DEFAULT_ZOOMSPEED')))) { Z.zoomSpeed = parseFloat(this.getResource('DEFAULT_ZOOMSPEED')); }
		if (!isNaN(parseFloat(this.getResource('DEFAULT_PANSPEED')))) { Z.panSpeed = parseFloat(this.getResource('DEFAULT_PANSPEED')); }
		if (!isNaN(parseFloat(this.getResource('DEFAULT_FADEINSPEED')))) { Z.fadeInSpeed = parseFloat(this.getResource('DEFAULT_FADEINSPEED')); }

		Z.navigatorVisible = parseInt(this.getResource('DEFAULT_NAVIGATORVISIBLE'), 10);
		Z.navigatorW = parseInt(this.getResource('DEFAULT_NAVIGATORWIDTH'), 10);
		Z.navigatorH = parseInt(this.getResource('DEFAULT_NAVIGATORHEIGHT'), 10);
		Z.navigatorL = parseInt(this.getResource('DEFAULT_NAVIGATORLEFT'), 10);
		Z.navigatorT = parseInt(this.getResource('DEFAULT_NAVIGATORTOP'), 10);
		Z.navigatorFit = this.getResource('DEFAULT_NAVIGATORFIT');
		Z.navigatorRectangleColor = this.getResource('DEFAULT_NAVIGATORRECTANGLECOLOR');

		Z.clickZoom = (this.getResource('DEFAULT_CLICKZOOM') != '0');
		Z.doubleClickZoom = (this.getResource('DEFAULT_DOUBLECLICKZOOM') != '0');
		Z.doubleClickDelay = parseFloat(this.getResource('DEFAULT_DOUBLECLICKDELAY'));
		Z.clickPan = (this.getResource('DEFAULT_CLICKPAN') != '0');
		Z.mousePan = (this.getResource('DEFAULT_MOUSEPAN') != '0');
		Z.constrainPan = (this.getResource('DEFAULT_CONSTRAINPAN') != '0');
		Z.constrainPanStrict = (this.getResource('DEFAULT_CONSTRAINPANSTRICT') != '0');
		Z.smoothPan = (Z.useCanvas && this.getResource('DEFAULT_SMOOTHPAN') != '0');
		Z.smoothPanEasing = parseInt(this.getResource('DEFAULT_SMOOTHPANEASING'), 10);
		Z.smoothPanGlide = parseInt(this.getResource('DEFAULT_SMOOTHPANGLIDE'), 10);
		Z.keys = (this.getResource('DEFAULT_KEYS') != '0');
		Z.canvas = (this.getResource('DEFAULT_CANVAS') != '0');
		Z.debug = parseInt(this.getResource('DEFAULT_DEBUG'), 10);

		Z.toolbarVisible = parseInt(this.getResource('DEFAULT_TOOLBARVISIBLE'), 10);
		Z.toolbarAutoShowHide = (Z.toolbarVisible != 0 && Z.toolbarVisible != 1 && Z.toolbarVisible != 6 && Z.toolbarVisible != 7 && Z.toolbarVisible != 8);
		Z.toolbarPosition = parseFloat(this.getResource('DEFAULT_TOOLBARPOSITION'));
		Z.logoVisible = (this.getResource('DEFAULT_LOGOVISIBLE') != '0');
		Z.logoCustomPath = this.getResource('DEFAULT_LOGOCUSTOMPATH');
		Z.minimizeVisible = (this.getResource('DEFAULT_MINIMIZEVISIBLE') != '0');
		Z.sliderVisible = (this.getResource('DEFAULT_SLIDERVISIBLE') != '0');
		Z.panButtonsVisible = (this.getResource('DEFAULT_PANBUTTONSVISIBLE') != '0');
		Z.resetVisible = (this.getResource('DEFAULT_RESETVISIBLE') != '0');
		Z.tooltipsVisible = (this.getResource('DEFAULT_TOOLTIPSVISIBLE') != '0');
		Z.helpVisible = parseInt(this.getResource('DEFAULT_HELPVISIBLE'), 10);
		Z.progressVisible = (this.getResource('DEFAULT_PROGRESSVISIBLE') != '0');

		Z.fullViewVisible = (this.getResource('DEFAULT_FULLVIEWVISIBLE') != '0');
		Z.fullScreenVisible = (this.getResource('DEFAULT_FULLSCREENVISIBLE') != '0');
		Z.fullPageVisible = (this.getResource('DEFAULT_FULLPAGEVISIBLE') != '0');
		Z.initialFullPage = (this.getResource('DEFAULT_INITIALFULLPAGE') != '0');
		Z.rotationVisible = (this.getResource('DEFAULT_ROTATIONVISIBLE') != '0');
		Z.initialR = this.getResource('DEFAULT_INITIALR');
		
		if (typeof params === 'object' && params !== null) {
								 
			for (var pName in params) {
				
				if (typeof params[pName] === 'function' && pName !== 'zOnAnnotationReady' && pName !== 'zOnReady') {
					// DEV NOTE: The Prototype.js library extends native data type prototypes and causes the for-in used to parse the optional parameters string
					// to fill the params object with extension functions that must be ignored. Exceptions added for Zoomify parameters that are functions.
					continue;
				} else if (typeof Z[Z.Utils.stringLowerCaseFirstLetter(pName.substr(1))] === 'undefined') {
					alert(unrecognizedParamAlert + ' ' +pName);
				} else {

					pValue = params[pName];

					if (!expressParamsEnabled && pName != 'zNavigatorVisible') {
						alert(expressParamsDisabledAlert + ' ' +pName);

					} else {				
						switch (pName) {

							case 'zInitialX' : // Default is null (centered).
								if (!isNaN(parseFloat(pValue))) { Z.initialX = parseFloat(pValue); }
								break;
							case 'zInitialY' : // Default is null (centered).
								if (!isNaN(parseFloat(pValue))) { Z.initialY = parseFloat(pValue); }
								break;
							case 'zInitialZoom' : // '1' to '100' recommended range (internally 0.1 to 1), default is null (zoom-to-fit view area).
								if (!isNaN(parseFloat(pValue))) {
									Z.initialZ = parseFloat(pValue);
									if (Z.initialZ && Z.initialZ != -1) { Z.initialZ /= 100; }
								}
								break;
							case 'zMinZoom' : // '1' to '100' recommended range (internally 0.1 to 1), default is null (zoom-to-fit view area).
								if (!isNaN(parseFloat(pValue))) {
									Z.minZ = parseFloat(pValue);
									if (Z.minZ && Z.minZ != -1) { Z.minZ /= 100; }
								}
								break;
							case 'zMaxZoom' : // '1' to '100' recommended range (internally 0.1 to 1), default is 1 (100%).
								if (!isNaN(parseFloat(pValue))) {
									Z.maxZ = parseFloat(pValue);
									if (Z.maxZ && Z.maxZ != -1) { Z.maxZ /= 100; }
								}
								break;

							case 'zNavigatorVisible' :  // '0'=hide, '1'=show, '2'= initially show then hide on mouse-out (default), '3'=initially hide then show when mouse over.
								Z.navigatorVisible = parseInt(pValue, 10);
								break;
							case 'zNavigatorRectangleColor' :  // Valid web color, '#' charact not required but permitted.
								Z.navigatorRectangleColor = pValue;
								break;

							case 'zToolbarVisible' :  // '0'=hide, '1'=show, '2'= initially show then hide on mouse-out (default), '3'=initially hide then show when mouse over, 4 and 5=same as 2 and 3 but minimize rather than hiding, 6 and 7= same as 1 and 2 but minimize buttons still visible (and toolbar overlaps display), 8 hides toolbar and keeps it hidden (supports external toolbar with editing functions fully enabled). On mobile devices behavior is forced from 2 and 3 to 4 and 5.
								Z.toolbarVisible = parseInt(pValue, 10);
								Z.toolbarAutoShowHide = (Z.toolbarVisible != 0 && Z.toolbarVisible != 1 && Z.toolbarVisible != 6 && Z.toolbarVisible != 7 && Z.toolbarVisible != 8);
								break;
							case 'zLogoVisible' :  // '0'=hide, '1'=show (default).
								if (pValue == '0') { Z.logoVisible = false; }
								break;								
							case 'zMinimizeVisible' :  // '0'=false, '1'=true (default).
								if (pValue == '0') { Z.minimizeVisible = false; }
								break;
							case 'zSliderVisible' :  // '0'=false, '1'=true (default).
								if (pValue == '0') { Z.sliderVisible = false; }
								break;
							case 'zPanButtonsVisible' :  // '0'=false, '1'=true (default).
								if (pValue == '0') { Z.panButtonsVisible = false; }
								break;
							case 'zResetVisible' :  // '0'=false, '1'=true (default).
								if (pValue == '0') { Z.resetVisible = false; }
								break;

							case 'zFullViewVisible' :  // '0'=false, '1'=true (default).
								if (pValue == '1') { 
									Z.fullScreenVisible = true;
									Z.fullPageVisible = false;
								} else if (pValue == '0') {
									Z.fullScreenVisible = false;
									Z.fullPageVisible = false;
								}
								break;
							case 'zFullScreenVisible' :  // '0'=false, '1'=true (default).
								if (pValue == '0') { 
									Z.fullScreenVisible = false;									Z.fullPageVisible = false;
								}
								break;
							case 'zFullPageVisible' :  // '0'=false (default), '1'=true.
								if (pValue == '1') {
									Z.fullScreenVisible = false;
									Z.fullPageVisible = true;
								}
								break;
							case 'zInitialFullPage' :  // '0'=false (default), '1'=true.
								if (pValue == '1') { Z.initialFullPage = true; }
								break;
							case 'zFullPageInitial' :  // Deprecated. Replaced with the above for consistency.
								alert(Z.Utils.getResource('ERROR_PARAMETERDEPRECATED') + ' zFullPageInitial is now zInitialFullPage');
								break;

							case 'zSkinPath' :
								Z.skinPath = pValue;
								break;
							case 'zTooltipsVisible' :  // '0'=hide, '1'=show (default).
								if (pValue == '0') { Z.tooltipsVisible = false; }
								break;
							case 'zHelpVisible' :  // '0'=hide, '1'=show (default), '2'=hide toolbar help, show annotation & markup help, '3'=reverse.
								Z.helpVisible = parseInt(pValue, 10);
								break;
							case 'zProgressVisible' :  // '0'=false, '1'=true (default).
								if (pValue == '0') { Z.progressVisible = false; }
								break;

							default :
								if (!proParamsEnabled) {
									alert(proParamsDisabledAlert + ' ' +pName);
								}
								break;
						}
					}
				}
			}
		}
		
		// Process or disallow special paths for annotation features.
		if (Z.Utils.stringValidate(Z.annotationPath) || Z.Utils.stringValidate(Z.saveHandlerPath)) {
			if (!enterpriseParamsEnabled) {
				alert(enterpriseParamsDisabledAlert);
			}
		}
		
		Z.Utils.validateImagePath();
	},
	
	resetParametersXYZ : function (params) {
		if (!isNaN(parseFloat(this.getResource('DEFAULT_INITIALX')))) { Z.initialX = parseFloat(this.getResource('DEFAULT_INITIALX')); }
		if (!isNaN(parseFloat(this.getResource('DEFAULT_INITIALY')))) { Z.initialY = parseFloat(this.getResource('DEFAULT_INITIALY')); }
		if (!isNaN(parseFloat(this.getResource('DEFAULT_INITIALZOOM')))) { Z.initialZ = parseFloat(this.getResource('DEFAULT_INITIALZOOM')); }
		if (!isNaN(parseFloat(this.getResource('DEFAULT_MINZOOM')))) { Z.minZ = parseFloat(this.getResource('DEFAULT_MINZOOM')); }
		if (!isNaN(parseFloat(this.getResource('DEFAULT_MAXZOOM')))) { Z.maxZ = parseFloat(this.getResource('DEFAULT_MAXZOOM')); }
				
		if (this.stringValidate(params)) {
			for (var i = 0, j = params.length; i < j; i++) {
				var nameValuePair = params[i];
				var sep = nameValuePair.indexOf('=');
				if (sep > 0) {
					var pName = nameValuePair.substring(0, sep)
					var pValue = nameValuePair.substring(sep + 1)
					if (this.stringValidate(pValue)) {
						switch (pName) {						
							case 'zInitialX' : // Default is null (centered).
								if (!isNaN(parseFloat(pValue))) { Z.initialX = parseFloat(pValue); }
								break;
							case 'zInitialY' : // Default is null (centered).
								if (!isNaN(parseFloat(pValue))) { Z.initialY = parseFloat(pValue); }
								break;
							case 'zInitialZoom' : // '1' to '100' recommended range (internally 0.1 to 1), default is null (zoom-to-fit view area).
								if (!isNaN(parseFloat(pValue))) {
									Z.initialZ = parseFloat(pValue);
									if (Z.initialZ && Z.initialZ != -1) { Z.initialZ /= 100; }
								}
								break;
							case 'zMinZoom' : // '1' to '100' recommended range (internally 0.1 to 1), default is null (zoom-to-fit view area).
								if (!isNaN(parseFloat(pValue))) {
									Z.minZ = parseFloat(pValue);
									if (Z.minZ && Z.minZ != -1) { Z.minZ /= 100; }
								}
								break;
							case 'zMaxZoom' : // '1' to '100' recommended range (internally 0.1 to 1), default is 1 (100%).
								if (!isNaN(parseFloat(pValue))) {
									Z.maxZ = parseFloat(pValue);
									if (Z.maxZ && Z.maxZ != -1) { Z.maxZ /= 100; }
								}
								break;
						}
					}
				}
			}
		}
	},
	
	// Process or disallow special paths for storage options.
	validateImagePath : function (slideOrStackPath) {
		var imgPath = (typeof slideOrStackPath !== 'undefined' && Z.Utils.stringValidate(slideOrStackPath)) ? slideOrStackPath : Z.imagePath;
		
		if (imgPath !== null) {
			var specialStorageDisabledAlert = this.getResource('DEFAULT_SPECIALSTORAGESUPPORTDISABLEDALERT');
			if (imgPath.toLowerCase().indexOf('.zif') != -1) {
				if (Z.zifSupported) {
					Z.tileSource = 'ZoomifyImageFile';
					Z.Utils.validateResponseArrayFunctionality();
				} else {
					alert(this.getResource('ALERT_ZIFREQUIRESNEWERBROWSER'));
				}
				
			} else if (!Z.Utils.stringValidate(Z.tileHandlerPath)) {
				Z.tileSource = 'ZoomifyImageFolder';

			} else if (imgPath.toLowerCase().indexOf('.pff') != -1) {
				if (Z.specialStorageEnabled) {
					Z.tileSource = 'ZoomifyPFFFile';

					// Build full tile handler path.
					var tHPF = Z.tileHandlerPath;

					// DEV NOTE: JavaScript cross-domain block conflicts with specifying server IP and port.
					//if (tHPF.substr(0,1) != '/') { tHPF = '/' + tHPF; }
					//if (Z.serverPort != '80') { tHPF = ':' + Z.serverPort + tHPF; }
					//tHPF = Z.serverIP + tHPF;

					Z.tileHandlerPathFull = tHPF;
				} else {
					alert(specialStorageDisabledAlert);
				}
			} else if (Z.Utils.stringValidate(Z.tileHandlerPath)) {
				if (Z.specialStorageEnabled) {
					 // Example image server protocol implementation.
					Z.tileSource = 'ImageServer';

					// Build full tile handler path.
					var tHPF = Z.tileHandlerPath;

					// DEV NOTE: JavaScript cross-domain block conflicts with specifying server IP and port.
					//if (tHPF.substr(0,1) != '/') { tHPF = '/' + tHPF; }
					//if (Z.serverPort != '80') { tHPF = ':' + Z.serverPort + tHPF; }
					//tHPF = Z.serverIP + tHPF;

					Z.tileHandlerPathFull = tHPF;
					
				} else {
					alert(specialStorageDisabledAlert);
				}
			}	
			
		}
	},
	
	getResource : function (resName) {
		// Access default values, constants, and localizable strings (tooltips, messages, errors).
		var resTxt = '';
		switch(resName) {				
			case 'DEFAULT_EXPRESSPARAMETERSENABLETEST' :
				// Use 'Enable Express parameters' to enable Express parameter support and value of DEFAULT_EXPRESSPARAMETERSDISABLEVALUE to disable.
				resTxt = 'Enable Express parameters';
				//resTxt = 'Changing This Violates License Agreement';
				break;
			case 'DEFAULT_EXPRESSPARAMETERSDISABLEVALUE' :
				resTxt = 'Changing This Violates License Agreement';
				break;
			case 'DEFAULT_EXPRESSPARAMETERSDISABLEDALERT' :
				resTxt = 'Support for this parameter is enabled only in the Zoomify Image Viewer included in the Zoomify HTML5 Express, Pro, and Enterprise editions: ';
				break;
				
			case 'DEFAULT_PROPARAMETERSENABLETEST' :
				// Use 'Enable Pro parameters' to enable Pro parameter support and value of DEFAULT_PARAMETERSDISABLEVALUE to disable.
				//resTxt = 'Enable Pro parameters';
				resTxt = 'Changing This Violates License Agreement';
				break;
			case 'DEFAULT_PROPARAMETERSDISABLEVALUE' :
				resTxt = 'Changing This Violates License Agreement';
				break;
			case 'DEFAULT_PROPARAMETERSDISABLEDALERT' :
				resTxt = 'Support for this parameter is enabled only in the Zoomify Image Viewer included in the Zoomify HTML5 Pro and Enterprise editions: ';
				break;

			case 'DEFAULT_SPECIALSTORAGESUPPORTENABLETEST' :
				// Use 'Enable special storage support' to enable Enterprise PFF and other special storage support and value of DEFAULT_SPECIALSTORAGESUPPORTDISABLEVALUE to disable.
				//resTxt = 'Enable special storage support';
				resTxt = 'Changing this violates License Agreement';
				break;
			case 'DEFAULT_SPECIALSTORAGESUPPORTDISABLEVALUE' :
				resTxt = 'Changing this violates License Agreement';
				break;
			case 'DEFAULT_SPECIALSTORAGESUPPORTDISABLEDALERT' :
				resTxt = 'Support for Zoomify Image File (PFF) storage and other special storage options is enabled only in the Zoomify Image Viewer included in the Zoomify HTML5 Enterprise edition.';
				break;

			case 'DEFAULT_ENTERPRISEPARAMETERSENABLETEST' :
				// Use 'Enable Enterprise parameters' to enable Enterprise parameter support and value of DEFAULT_ENTERPRISEPARAMETERSDISABLEVALUE to disable.
				//resTxt = 'Enable Enterprise parameters';
				resTxt = 'Changing this violates License Agreement';
				break;
			case 'DEFAULT_ENTERPRISEPARAMETERSDISABLEVALUE' :
				resTxt = 'Changing this violates License Agreement';
				break;
			case 'DEFAULT_ENTERPRISEPARAMETERSDISABLEDALERT' :
				resTxt = 'Support for this parameter is enabled only in the Zoomify Image Viewer included in the Zoomify HTML5 Enterprise edition: ';
				break;

			case 'DEFAULT_HEADERSTARTBYTE' :
				resTxt = '0';
				break;
			case 'DEFAULT_HEADERENDBYTEZIF' :
				resTxt = '8192';
				break;
			case 'DEFAULT_CHUNKSIZE' :
				// Number of offsets or byte counts to request when one is needed.  Offsets
				// are 8 bytes each while byte counts are 4 bytes each.
				if (Z.tileSource == 'ZoomifyImageFile') {
					resTxt = '1024';
				} else {
					resTxt = '256';
				}
				break;

			case 'DEFAULT_TILEW' :
				resTxt = '256';
				break;
			case 'DEFAULT_TILEH' :
				resTxt = '256';
				break;
			case 'DEFAULT_IMAGESLOADINGMAX' :
				resTxt = '300';
				break;
			case 'DEFAULT_IMAGELOADTIMEOUT' :
				resTxt = '60000';	// 60 seconds.
				break;
			case 'DEFAULT_TIERSMAXSCALEUP' :
				resTxt = '1.15';
				break;
			case 'DEFAULT_TILESMAXCACHE' :
				// Alternative implementation: reduce cache max on mobile devices. Currently not implemented because RAM less limited than bandwidth.
				//if (!Z.mobileDevice) {
					resTxt = '300';	// At average 10K / tile, average 3MB max cache - 30MB if stored uncompressed - plus whatever browser caches by default.
				//} else {
				//	resTxt = '50';	// At average 10K / tile, average 0.5MB max cache - 5MB if stored uncompressed - plus whatever browser caches by default.
				//}
				break;
			case 'DEFAULT_BACKFILLTHRESHOLD3' :
				resTxt = '6';
				break;
			case 'DEFAULT_BACKFILLDYNAMICADJUST' :
				resTxt = '3';
				break;
			case 'DEFAULT_BACKFILLTHRESHOLD2' :
				resTxt = '5';
				break;
			case 'DEFAULT_BACKFILLCHOICE2' :
				resTxt = '3';
				break;
			case 'DEFAULT_BACKFILLTHRESHOLD1' :
				resTxt = '3';
				break;
			case 'DEFAULT_BACKFILLCHOICE1' :
				resTxt = '2';
				break;
			case 'DEFAULT_BACKFILLCHOICE0' :
				resTxt = '0';
				break;
			case 'DEFAULT_PANBUFFER' :
				// Typical display area dimensions of 900 x 550 pixels requires 12 tiles (4 x 3)
				// if pan buffer set to 1 (no buffer), 24 tiles (6 x 4) if set to 1.5, and 40 (8 x 5)
				// if set to 2.  If zoomed between tiers needed tiles can double or triple (rare).
				if (!Z.mobileDevice) {
					resTxt = '1.5';
				} else {
					resTxt = '1';
				}
				// Enlarge tile buffer if rotation enabled.
				if (Z.rotationVisible) { resTxt = '2'; }
				break;
			case 'DEFAULT_BACKFILLBUFFER' :
				// Implemented for images with 7 or more tiers where tier 3 backfill is insufficient to hide tile gaps and where deep zoom would
				// cause scaling of tier 3 to exceed maximum size supported by browsers. See additional notes in function scaleTierToZoom.
				if (!Z.mobileDevice) {
					resTxt = '2';
				} else {
					resTxt = '1';
				}
				break;
			case 'DEFAULT_CANVAS' :  // '0'=false, '1'=true.
				resTxt = '1';
				break;
			case 'DEFAULT_UIELEMENTBASEZINDEX' :  // Toolbar, Navigator, and Annotation Panel add 1, 2, and 3 to base, respectively.
				resTxt = '2000';
				break;
				
			case 'DEFAULT_VALIDATEVIEWRETRYLIMIT' : 
				resTxt = '2';
				break;
			case 'DEFAULT_VALIDATEVIEWRETRYDELAY' : 
				resTxt = '1000';
				break;

			case 'DEFAULT_DEBUG' :  // '0'=disable, '1'=enable, '2'=enable with tile name labels and tracing, '3'=enable without tile names or tracing but with validate view tile loading values.
				resTxt = '0';
				break;

			case 'DEFAULT_PANSPEED' :
				resTxt = '5'; // '1'=slow to '10'=fast, default is '5'.
				break;
			case 'DEFAULT_PANSTEPDISTANCE' :
				resTxt = '10'; // 5 * 10 = 50 pixel step per 0.1 second interval.
				break;
			case 'DEFAULT_ZOOMSPEED' :
				resTxt = '5'; // '1'=slow to '10'=fast, default is '5'.
				break;
			case 'DEFAULT_ZOOMSTEPDISTANCE' :
				resTxt = '0.02'; // 5 * 0.02 = .1 percent step default.
				break;
			case 'DEFAULT_ZAPSTEPDURATION' :
				resTxt = '30';  // Milliseconds.
				break;
			case 'DEFAULT_ZAPTVSTEPS' :
				resTxt = '20'; // 800 / 20 = 0.04 seconds per step default with variable distance per step.
				break;
			case 'DEFAULT_ZAPTVDURATION' :
				resTxt = '800'; // 800 / 20 = 0.04 seconds per step default with variable distance per step.
				break;
			case 'DEFAULT_CLICKZOOMTIERSKIPTHRESHOLD' :
				resTxt = '0.2';  // % of zoom delta from exact next tier.
				break;
			case 'DEFAULT_GESTURETESTDURATION' :
				resTxt = '10';  // Milliseconds.
				break;
			case 'DEFAULT_MOUSEWHEELCOMPLETEDURATION' :
				resTxt = '300'; // Milliseconds.
				break;
			case 'DEFAULT_FADEINSPEED' :
				resTxt = '5'; // '1'=slow to '10'=fast, default is '5'.
				break;
			case 'DEFAULT_FADEINSTEP' :
				resTxt = '0.067'; // 0.067 * default fade in speed of 5 = 0.335 x 3 steps to get over 1, at 50 milliseconds per step = 0.2 seconds to fade-in.
				break;

			case 'DEFAULT_KEYS' :
				resTxt = '1'; // '0'=disable, '1'=enable (default).
				break;
			case 'DEFAULT_MOUSEPAN' :
				resTxt = '1'; // '0'=disable, '1'=enable (default).
				break;
			case 'DEFAULT_CLICKPAN' :
				resTxt = '1'; // '0'=disable, '1'=enable (default).
				break;
			case 'DEFAULT_CLICKZOOM' :
				resTxt = '1'; // '0'=disable, '1'=enable (default).
				break;
			case 'DEFAULT_DOUBLECLICKZOOM' :
				resTxt = '1'; // '0'=disable, '1'=enable (default).
				break;
			case 'DEFAULT_DOUBLECLICKDELAY' :
				resTxt = '250'; // Milliseconds.
				break;			
			case 'DEFAULT_CONSTRAINPAN' :
				resTxt = '1'; // '0'=false, '1'=true (default).
				break;
			case 'DEFAULT_CONSTRAINPANSTRICT' :
				resTxt = '0'; // '0'=false (default), '1'=true.
				break;
			case 'DEFAULT_SMOOTHPAN' :
				resTxt = '1'; // '0'=false, '1'=true (default).
				break;
			case 'DEFAULT_SMOOTHPANEASING' :
				resTxt = '2'; // '1'=direct, '2'=fluid (default), '3'=gentle, '4'=relaxed, '5'=loose;
				break;
			case 'DEFAULT_SMOOTHPANGLIDE' :
				resTxt = '2'; // '1'=none, '2'=fluid (default), '3'=gentle, '4'=relaxed, '5'=loose;
				break;
				
			case 'DEFAULT_INITIALX' :
				resTxt = null;
				break;
			case 'DEFAULT_INITIALY' :
				resTxt = null;
				break;
			case 'DEFAULT_INITIALZOOM' :
				resTxt = null; // '0.01' to '0.5' recommended range, default is null (zoom-to-fit view area).
				break;
			case 'DEFAULT_MINZOOM' :
				resTxt = null; // '0.01' to '0.5' recommended range, default is null (zoom-to-fit view area).
				break;
			case 'DEFAULT_MAXZOOM' :
				resTxt = '1'; // '0.5' to '3' recommended range, default is '1' (100%).
				break;

			case 'DEFAULT_BACKGROUNDCOLOR' :
				resTxt = '#FBFAFA';
				break;
			case 'DEFAULT_BACKGROUNDCOLORNOALPHA' :
				resTxt = '#FBFAFA';
				break;
			case 'DEFAULT_BACKGROUNDCOLORLIGHT' :
				resTxt = '#FEFEFE';
				break;
			case 'DEFAULT_BACKGROUNDALPHA' :
				resTxt = '0.75';
				break;
			case 'DEFAULT_BACKGROUNSMALLDALPHA' :
				resTxt = '0.75';
				break;
			case 'DEFAULT_BUTTONBORDERCOLOR' :
				resTxt = '#C0C0C0';
				break;

			case 'DEFAULT_SKINXMLFILE' :
				resTxt = 'skinFiles.xml';
				break;
			case 'DEFAULT_SKINXMLPATH' :
				resTxt = 'Assets/Skins/Default';
				break;
			case 'DEFAULT_SKINMODE' :
				resTxt = '0'; // '0'=autoswitch if mobile device (default), '1'=always standard, '2'= always large.
				break;

			case 'DEFAULT_NAVIGATORVISIBLE' :
				resTxt = '2';  // '0'=hide, '1'=show, '2'=show/hide (default), '3'=hide/show.
				break;
			case 'DEFAULT_NAVIGATORWIDTH' :
				resTxt = '150'; // Pixels.
				break;
			case 'DEFAULT_NAVIGATORHEIGHT' :
				resTxt = '100'; // Pixels.
				break;
			case 'DEFAULT_NAVIGATORLEFT' :
				resTxt = '-1'; // Pixels from left viewport edge.
				break;
			case 'DEFAULT_NAVIGATORTOP' :
				resTxt = '-1'; // Pixels from top viewport edge.
				break;
			case 'DEFAULT_NAVIGATORFIT' :
				resTxt = null;
				break;
			case 'DEFAULT_NAVIGATORRECTANGLECOLOR' :
				resTxt = '#0000FF';
				break;

			case 'DEFAULT_TOOLBARVISIBLE' :
				resTxt = '4';  // '0'=hide, '1'=show, '2'=show/hide (default), '3'=hide/show, '4' & '5'=same as 2 and 3 but minimize rather than hiding. 8 hides toolbar and keeps it hidden (supports external toolbar with editing functions fully enabled). Note: minimize forced if setting is 2 or 3 and browser is on mobile device (no mouse-over).
				break;
			case 'DEFAULT_TOOLBARPOSITION' :
				resTxt = '1'; // '0'=top, '1'=bottom (default).
				break;
			case 'DEFAULT_TOOLTIPSVISIBLE' :
				resTxt = '1'; // '0'=false, '1'=true (default).
				break;
			case 'DEFAULT_HELPVISIBLE' :
				resTxt = '1'; // '0'=hide, '1'=show (default), '2'=hide toolbar help, show annotation & markup help, '3'=reverse.
				break;

			case 'DEFAULT_LOGOVISIBLE' :
				resTxt = '1'; // '0'=false, '1'=true (default).
				break;
			case 'DEFAULT_LOGOCUSTOMPATH' :
				resTxt = null;
				break;
			case 'DEFAULT_MINIMIZEVISIBLE' :
				resTxt = '1'; // '0'=false, '1'=true (default).
				break;
			case 'DEFAULT_SLIDERVISIBLE' :
				resTxt = '1'; // '0'=false, '1'=true (default).
				break;
			case 'DEFAULT_SLIDERTESTDURATION' :
				resTxt = '10';  // Milliseconds.
				break;
			case 'DEFAULT_PANBUTTONSVISIBLE' :
				resTxt = '1'; // '0'=false, '1'=true (default).
				break;
			case 'DEFAULT_RESETVISIBLE' :
				resTxt = '1'; // '0'=false, '1'=true (default).
				break;

			case 'DEFAULT_FULLVIEWVISIBLE' :
				resTxt = '1'; // '0'=false, '1'=true (default).
				break;
			case 'DEFAULT_FULLSCREENVISIBLE' :
				resTxt = '1'; // '0'=false, '1'=true (default).
				break;
			case 'DEFAULT_FULLVIEWBACKCOLOR' :
				resTxt = 'white';
				break;
			case 'DEFAULT_FULLPAGEVISIBLE' :
				resTxt = '0'; // '0'=false (default), '1'=true.
				break;
			case 'DEFAULT_INITIALFULLPAGE' :
				resTxt = '0'; // '0'=false (default), '1'=true.
				break;

			case 'DEFAULT_FULLVIEWEXITEXTERNALBUTTONCOLOR' :
				resTxt = '	#F8F8F8'; // Very light gray.
				break;

			case 'DEFAULT_ROTATIONVISIBLE' :
				resTxt = '0'; // '0'=false (default), '1'=true.
				break;
			case 'DEFAULT_INITIALR' :
				resTxt = '0'; // Degrees
				break;				

			case 'DEFAULT_PROGRESSVISIBLE' :
				resTxt = '1'; // '0'=false, '1'=true (default).
				break;
			case 'DEFAULT_PROGRESSDURATION' :
				resTxt = '500';  // Milliseconds.
				break;
			case 'DEFAULT_PROGRESSTEXT' :
				resTxt = ' ';  // Blank.
				break;
			case 'DEFAULT_PROGRESSTEXTCOLOR' :
				resTxt = '#000000'; // Black.
				break;

			case 'DEFAULT_HELPSCREENCOLOR' :
				resTxt = 'lightgray';
				break;
			case 'DEFAULT_HELPBUTTONCOLOR' :
				resTxt = 'white';
				break;

			case 'DEFAULT_MESSAGESCREENCOLOR' :
				resTxt = 'lightgray';
				break;
			case 'DEFAULT_MESSAGEBUTTONCOLOR' :
				resTxt = 'white';
				break;
				
			case 'ALERT_ROTATIONREQUIRESNEWERBROWSER' :
				resTxt = 'Rotation requires a newer browser version. Please consider upgrading to the current release of your browser.';
				break;
			case 'ALERT_ZIFREQUIRESNEWERBROWSER' :
				resTxt = 'Viewing Zoomify Images stored in the ZIF format requires a newer browser version. Please consider upgrading to the current release of your browser.';
				break;
				
			case 'ALERT_HOWTOHELPREMINDER' :
				resTxt = '\nClick the \'?\' button for help.';
				break;
				
			case 'ERROR_ERROR' :
				resTxt = 'error';
				break;
		
			case 'ERROR_MESSAGEDURATION' :
				resTxt = '3000';
				break;
			case 'ERROR_MESSAGEDURATIONMEDIUM' :
				resTxt = '1500';
				break;	
			case 'ERROR_MESSAGEDURATIONSHORT' :
				resTxt = '750';
				break;			
				
			case 'ERROR_UNRECOGNIZEDPARAMETERALERT' :
				resTxt = 'Parameter unrecognized or deprecated - see the Parameters List documentation: ';
				break;		
			case 'ERROR_PARAMETERDEPRECATED' :
				resTxt = 'Parameter deprecated - please replace: ';
				break;
				
			case 'ERROR_UNSUPPORTEDLOCALVIEWING-BROWSER' :
				resTxt = 'Recent versions of most browsers allow dynamic content loading (such as viewing of Zoomify Images) only from a web server.  Please change your browser settings (see READ ME FIRST file for details) or use FireFox or an earlier version of your browser for local viewing.';
				break;
			case 'ERROR_UNSUPPORTEDLOCALVIEWING-FORMAT-ZIF' :
				resTxt = 'Browsers allow ZIF file viewing only from a web server.  Please use Zoomify Image folders for local viewing.';
				break;
			case 'ERROR_UNSUPPORTEDLOCALVIEWING-FORMAT-PFF' :
				resTxt = 'Browsers allow PFF file viewing only from a web server.  Please use Zoomify Image folders for local viewing.';
				break;
			case 'ERROR_IMAGEPATHINVALID' :
				resTxt = 'Image failed to load: possible invalid path, missing image, or network error.';
				break;
			case 'ERROR_TILEPATHINVALID' :
				resTxt = 'Sorry!  Part of this view is not refreshing.  The network may be slow, or the website may be missing a file:  ';
				break;
			case 'ERROR_VALIDATEVIEW' :
				resTxt = 'Sorry!  Part of this view is not refreshing. The network\nmay be slow, or the website may be missing a file.  ';
				break;
			case 'ERROR_TILEPATHINVALID-ZIF' :
				resTxt = 'Sorry!  Part of this view is not refreshing.  The network may be slow, or the ZIF file may be faulty:  ';
				break;
			case 'ERROR_MAKINGNETWORKREQUEST-ZIFBYTERANGE' :
				resTxt = 'Error loading image: ZIF file data request failed. Request content type: ';
				break;
			case 'ERROR_MAKINGNETWORKREQUEST-ZIFBYTES' :
				resTxt = 'Error loading image: ZIF file invalid.';
				break;
			case 'ERROR_XMLHTTPREQUESTUNSUPPORTED' :
				resTxt = 'Browser does not support XMLHttpRequest.';
				break;
			case 'ERROR_MAKINGNETWORKREQUEST-IMAGEXML' :
				resTxt = 'Error loading image: please make sure image path in web page matches image folder location on webserver.';
				break;
			case 'ERROR_MAKINGNETWORKREQUEST-TOOLBARSKINSXML' :
				resTxt = "Error loading toolbar - skin files not found: please verify that the folders 'Assets/Skins/Default' are in same folder as the web page displaying the Viewer, or add zSkinPath parameter to web page. The zSkinPath parameter may be required if using a content management system such as Drupal, Joomla, or WordPress."; // Quotes reversed to display quoted single quotes.
				break;
			case 'ERROR_MAKINGNETWORKREQUEST-SLIDESXML' :
				resTxt = 'Error loading slides: please make sure slide path in web page matches slides folder location on webserver.';
				break;
			case 'ERROR_MAKINGNETWORKREQUEST' :
				resTxt = 'Error making network request:\npossible invalid path or network error.';
				break;
			case 'ERROR_NETWORKSECURITY' :
				resTxt = 'Error related to network security: ';
				break;
			case 'ERROR_NETWORKSTATUS' :
				resTxt = 'Error related to network status: ';
				break;
			case 'ERROR_NETWORKSTATUSRANGEREQUESTS' :
				resTxt = 'Network error. If using ZIF storage, setting MIME type on web server may be necessary. See READ ME FIRST file in ZIF Storage folder or contact Support: ';
				break;
			case 'ERROR_CONVERTINGXMLTEXTTODOC' :
				resTxt = ' converting XML text to XML doc (DOMParser): ';
				break;
			case 'ERROR_CONVERTINGXMLDOCTOTEXT' :
				resTxt = ' converting XML doc to XML text (DOMParser): ';
				break;
			case 'ERROR_XMLDOMUNSUPPORTED' :
				resTxt = 'Browser does not support XML DOM.';
				break;
			case 'ERROR_XMLDOCINVALID' :
				resTxt =  'XML Doc invalid.';
				break;
			case 'ERROR_XMLINVALID' :
				resTxt =  'XML invalid.';
				break;
			case 'ERROR_IMAGEXMLINVALID' :
				resTxt =  'Image XML invalid.';
				break;
			case 'ERROR_IMAGEPROPERTIESXMLINVALID' :
				resTxt =  'Image properties XML invalid.';
				break;
			case 'ERROR_IMAGEPROPERTIESINVALID' :
				resTxt =  'Image properties invalid.';
				break;				
			case 'ERROR_IMAGEPROPERTIESPARAMETERINVALID' :
				resTxt =  'Image properties parameter invalid.';
				break;
			case 'ERROR_IMAGETILECOUNTINVALID' :
				resTxt =  'Image tile count does not match value in image XML. If the count is invalid display problems can result.';
				break;
			case 'ERROR_EXECUTINGCALLBACK' :
				resTxt = ' while executing callback: ';
				break;
			case 'ERROR_IMAGEREQUESTTIMEDOUT' :
				resTxt = '\nImage tile request not fulfilled within time period expected';
				break;
			case 'ERROR_NAVIGATORIMAGEPATHINVALID' :
				resTxt = 'Navigator image failed to load: possible invalid path, missing image, or network error.';
				break;
			case 'ERROR_SKINXMLINVALID' :
				resTxt = 'Skin XML invalid.';
				break;
			case 'ERROR_SKINXMLMISSINGNAMES' :
				resTxt = 'The skin XML file has one or more faulty name lines.';
				break;
			case 'ERROR_UNKNOWNELEMENTSTYLE' :
				resTxt = 'Unknown element style - no known method to identify.';
				break;
			case 'ERROR_UNKNOWNMOUSEPOSITION' :
				resTxt = 'Unknown mouse position - no known method to calculate.';
				break;
			case 'ERROR_UNKNOWNMOUSESCROLL' :
				resTxt = 'Unknown mouse scroll - no known method to calculate.';
				break;
			case 'ERROR_UNKNOWNWINDOWSIZE' :
				resTxt = 'Unknown window size - no known method to calculate.';
				break;

			case 'TIP_LOGO' :
				resTxt = 'Launch Zoomify Website';
				break;
			case 'TIP_MINIMIZE' :
				resTxt = 'Minimize Toolbar';
				break;
			case 'TIP_EXPAND' :
				resTxt = 'Expand Toolbar';
				break;
			case 'TIP_ZOOMOUT' :
				resTxt = 'Zoom Out';
				break;
			case 'TIP_SLIDER' :
				resTxt = 'Zoom In And Out';
				break;
			case 'TIP_ZOOMIN' :
				resTxt = 'Zoom In';
				break;
			case 'TIP_PANLEFT' :
				resTxt = 'Pan Left';
				break;
			case 'TIP_PANUP' :
				resTxt = 'Pan Up';
				break;
			case 'TIP_PANDOWN' :
				resTxt = 'Pan Down';
				break;
			case 'TIP_PANRIGHT' :
				resTxt = 'Pan Right';
				break;
			case 'TIP_RESET' :
				resTxt = 'Reset Initial View\nAlt-Click: Prior View';
				break;
				
			case 'TIP_TOGGLEFULLVIEW' :
				resTxt = 'Enter Full View';
				break;				
			case 'TIP_TOGGLEFULLVIEWEXIT' :
				resTxt = 'Exit Full View';
				break;
			case 'TIP_TOGGLEFULLVIEWEXITEXTERNAL' :
				resTxt = 'Exit Full View';
				break;
				
			case 'TIP_HELP' :
				resTxt = 'Show Help';
				break;				
				
			case 'TIP_HELPOK' :
				resTxt = 'Close Help Display';
				break;			
				
			case 'TIP_MESSAGEOK' :
				resTxt = 'Accept And Close Message';
				break;
			case 'TIP_MESSAGECANCEL' :
				resTxt = 'Decline And Close Message';
				break;
				
			case 'UI_LOGOLINKDISPLAY' :
				resTxt = 'www.zoomify.com';
				break;
			case 'UI_LOGOLINK' :
				resTxt = 'http://www.zoomify.com';
				break;
			case 'UI_LOGOLINKTARGET' :
				resTxt = '_blank';
				break;

			case 'UI_NAVIGATORACCESSIBILITYALTATTRIBUTE' :
				resTxt = "Navigator Bird's Eye View"; // Quotes reversed to support possessive use.
				break;
			case 'UI_FVCANCELBUTTONTEXT' :
				resTxt = 'X';
				break;
				
			case 'UI_HELPDISPLAYWIDTH' :
				resTxt = '430';
				break;
			case 'UI_HELPDISPLAYHEIGHT' :
				resTxt = '300';
				break;
			case 'UI_HELPOKBUTTONTEXT' :
				resTxt = 'OK';
				break;

			case 'UI_MESSAGEDISPLAYWIDTH' :
				resTxt = '430';
				break;
			case 'UI_MESSAGEDISPLAYHEIGHT' :
				resTxt = '84';
				break;
			case 'UI_MESSAGECANCELBUTTONTEXT' :
				resTxt = 'Cancel';
				break;
			case 'UI_MESSAGEOKBUTTONTEXT' :
				resTxt = 'OK';
				break;
				
			case 'CONTENT_HELPTOOLBAR' :
				resTxt = '<p align=%22center%22><font face=%22Arial,Helvetica,sans-serif%22><strong>Viewer Help</strong></font></p>'
				+ '<p align=%22justify%22><font face=%22Arial,Helvetica,sans-serif%22>To explore this image, simply click the image to zoom, double-click to zoom out, or click-drag to pan.'
				+ '<br><br>The Navigator thumbnail overview can also be clicked or click-dragged to pan.'
				+ '<br><br>Use the Toolbar for exact navigation - if using a mouse, hold it over any button to see a helpful tip.'
				+ '</font></p>';
				break;

			default:
				resTxt = 'Unexpected resource request';
		}
		return resTxt;
	},



	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
	//:::::::::::::::::::::::::: ELEMENT & OBJECT UTILITY FUNCTIONS ::::::::::::::::::::::
	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
		
	clearDisplay : function (display) {
		// Completely clear viewport or other display including prior tiles better than backfill. Subsequent 
		// redraw of new tiles will leave gaps with backfill showing rather than tiles from prior view.
		if (display) {
			if (Z.useCanvas && display.tagName == 'CANVAS') {
				Z.Utils.clearCanvas(display);
			} else {
				while (display.hasChildNodes()) {
				 	display.removeChild(display.lastChild);
				}
			}
		}
	},
	
	clearCanvas : function (canvas) {
		var ctx = canvas.getContext('2d');
		ctx.save();
		ctx.setTransform(1,0,0,1,0,0);
		ctx.clearRect(0,0,ctx.canvas.width,ctx.canvas.height);
		ctx.restore();
	},
	
	deleteDiv : function (divID) {
		var targetDiv = document.getElementById(divID);
		while (targetDiv.hasChildNodes()) {
			targetDiv.removeChild(targetDiv.lastChild);
		}
		targetDiv.parentNode.removeChild(targetDiv);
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

	// For loop enables more than one function call to be assigned to a callback event.
	// Timer permits completion of callback-related events such as mouseup during updateView.				
	validateCallback : function (callbackEvent) {
		for (var i = 0, j = Z.callbacks.length; i < j; i++) {
			var callback = Z.callbacks[i];
			if (callback.callbackEvent == callbackEvent && typeof callback === 'object' && typeof callback.callbackFunction === 'function') {
				switch (callbackEvent) {
					case 'viewZoomingGetCurrentZoom' :
						var currentZ = Z.Viewport.getZoom();
						Z.Utils.functionCallWithDelay(function () { callback.callbackFunction(currentZ); }, 10);
						break;
					case 'viewUpdateCompleteGetLabelIDs' :
						var labelIDsInView = Z.Viewport.getLabelIDsInCurrentView(false);
						Z.Utils.functionCallWithDelay(function () { callback.callbackFunction(labelIDsInView); }, 10);
						break;
					case 'viewUpdateCompleteGetLabelInternalIDs' :
						var labelInternalIDsInView = Z.Viewport.getLabelIDsInCurrentView(true);
						Z.Utils.functionCallWithDelay(function () { callback.callbackFunction(labelInternalIDsInView); }, 10);
						break;
					case 'labelSavedGetJSONObject' :
						var labelCurr = Z.Viewport.getCurrentLabel();
						if (labelCurr) {
							var labelIDCurrent = labelCurr.internalID;
							var jsonLabelObject = Z.Viewport.getLabelJSONObject(labelIDCurrent, true);
							Z.Utils.functionCallWithDelay(function () { callback.callbackFunction(jsonLabelObject); }, 10);
						}
						break;
					case 'labelCreatedGetInternalID' :
						if (Z.Viewport && !Z.Viewport.getParsingXML()) {
							var labelCurr = Z.Viewport.getCurrentLabel();
							if (labelCurr) {
								var labelIDCurrent = labelCurr.internalID;
								Z.Utils.functionCallWithDelay(function () { callback.callbackFunction(labelIDCurrent); }, 10);
							}
						}
						break;
					case 'labelSelectedInViewportGetIDs' :
						if (Z.Viewport) {
							var labelCurr = Z.Viewport.getCurrentLabel();
							if (labelCurr) {
								Z.Utils.functionCallWithDelay(function () { callback.callbackFunction(labelCurr.id, labelCurr.internalID); }, 10);
							}
						}
						break;
					case 'currentLabelChangedGetID' :
						if (Z.Viewport) {
							var labelCurr = Z.Viewport.getCurrentLabel();
							if (labelCurr) {
								Z.Utils.functionCallWithDelay(function () { callback.callbackFunction(labelCurr.id, labelCurr.internalID); }, 10);
							}
						}
						break;
					default :
						Z.Utils.functionCallWithDelay(callback.callbackFunction, 10);
				}
			}
		}
	},
	
	createContainerElement : function (tagName, id, display, position, overflow, width, height, left, top, borderStyle, borderWidth, background, margin, padding, whiteSpace, cursor, preventSelect) {
		var emptyContainer = document.createElement(tagName);
		if (this.stringValidate(id)) { emptyContainer.id = id; }
		var ecS = emptyContainer.style;
		ecS.display = (this.stringValidate(display)) ? display : 'inline-block';
 		ecS.position = (this.stringValidate(position)) ? position : 'static';
 		ecS.overflow = (this.stringValidate(overflow)) ? overflow : 'hidden';
 		if (tagName == 'canvas') {
 			if (this.stringValidate(width)) { emptyContainer.setAttribute('width', width); }
 			if (this.stringValidate(height)) { emptyContainer.setAttribute('height', height); }
 		} else {
 			if (this.stringValidate(width)) { ecS.width = width; }
 			if (this.stringValidate(height)) { ecS.height = height; }
 		}
 		if (this.stringValidate(left)) { ecS.left = left; }
 		if (this.stringValidate(top)) { ecS.top = top; }
 		ecS.borderStyle = (this.stringValidate(borderStyle)) ? borderStyle : 'none';
 		ecS.borderWidth = (this.stringValidate(borderWidth)) ? borderWidth : '0px';
 		ecS.borderColor = '#696969';
 		ecS.background = (this.stringValidate(background)) ? background : 'transparent none';
 		ecS.margin = (this.stringValidate(margin)) ? margin : '0px';
 		ecS.padding = (this.stringValidate(padding)) ? padding : '0px';
 		ecS.whiteSpace = (this.stringValidate(whiteSpace)) ? whiteSpace : 'normal';
 		if (this.stringValidate(cursor)) { ecS.cursor = cursor; } // No explicit default assignment.
		if (preventSelect !== 'undefined' && preventSelect) {
			Z.Utils.addEventListener(emptyContainer, 'touchstart', Z.Utils.preventDefault);
			Z.Utils.addEventListener(emptyContainer, 'mousedown', Z.Utils.preventDefault);
			Z.Utils.addEventListener(emptyContainer, 'contextmenu', Z.Utils.preventDefault);
		}
		return emptyContainer;
	},

	createCenteredElement : function (elmt, id) {
		// Note that id is assigned to inner centered container not to embedded text node. To access use
		// firstChild, for example: var textNode = document.getElementById('myTextNode').firstChild;
		var div = this.createContainerElement('div');
		var html = [];
		html[html.length] = '<div style="#position:relative; display:table; height:100%; width:100%; border:none; margin:0px; padding:0px; overflow:hidden; text-align:left;">';
		html[html.length] = '<div style="#position:absolute; display:table-cell; #top:50%; width:100%; border:none; margin:0px; padding:0px; vertical-align:middle;">';
		html[html.length] = '<div id="' + id + '"; style="#position:relative; width:100%; #top:-50%; border:none; margin:0px; padding:0px; text-align:center;"></div></div></div>';

		// Debug option: console.log(html.toString());
		div.innerHTML = html.join('');
		div = div.firstChild;
		var innerDiv = div;
		var innerDivs = div.getElementsByTagName('div');
		while (innerDivs.length > 0) {
			innerDiv = innerDivs[0];
			innerDivs = innerDiv.getElementsByTagName('div');
		}
		innerDiv.appendChild(elmt);
		return div;
	},

	createTextElement : function (id, value, width, height, left, top, padding, border, borderWidth, readOnly, fontFamily, fontSize, resize, columns, rows, overflowX, overflowY, wrap) {
		var textBox = Z.Utils.createContainerElement('div', 'textBoxFor-' + id, 'inline-block', 'absolute', 'hidden', width, height, left, top, border, borderWidth, 'white', '0px', padding, 'normal');
		var textArea = document.createElement('textarea');
		textBox.appendChild(textArea);
		var ntA = textArea;
		var ntaS = ntA.style;
		ntA.id = id;
		ntA.value = value;
		ntA.readOnly = readOnly;
		ntaS.width = '100%';
		ntaS.height = '100%';
		ntaS.margin = '0';
		ntaS.border = '0';
		if (this.stringValidate(fontFamily)) { ntaS.fontFamily = fontFamily; }
		if (this.stringValidate(fontSize)) { ntaS.fontSize = fontSize; }
		if (this.stringValidate(resize)) { ntaS.resize = resize; }
		if (this.stringValidate(columns)) { ntA.columns = columns; }
		
		// Support single-line, non-wrapping, no scrollbar textarea (use createTextNode for labels).
		if (this.stringValidate(rows)) { ntA.rows = rows; }
		if (this.stringValidate(overflowX)) { ntaS.overflowX = overflowX; }
		if (this.stringValidate(overflowY)) { ntaS.overflowY = overflowY; }
		if (this.stringValidate(wrap)) {
			ntA.wrap = wrap;
			// DEV NOTE: Alternative implementation - may require overlow='auto' and/or whiteSpace='pre'.  
			if (wrap == 'off') { ntaS.whiteSpace = 'nowrap'; }
		}
		
		return textBox;
	},

	createSelectElement : function (listID, listTitle, dataProvider, listW, listX, listY, fontSize, visible, handler, handlerType) {
		// Create list.
		var sList = document.createElement('select');
		sList.id = listID;
		if (Z.Utils.stringValidate(listTitle) && listTitle != 'none') { sList.options[0] = new Option(listTitle, null); } // First option, set without value.
		for (var i = 0, j = dataProvider.length; i < j; i++) {
			sList.options[sList.options.length] = new Option(dataProvider[i].text, dataProvider[i].value);
		}
		
		// Assigning handler to mousedown event allows handler to set selected element to null and then assign change handler which
		// enables reselection of current element in list which would otherwise not trigger a change event. Alternative is to assign handler 
		// to onchange event. Additional note: if no need to remove handler, direct assignment is possible as follows: sList.onchange = handler;
		var hType = (typeof handlerType !== 'undefined' && handlerType !== null) ? handlerType : 'change';
		Z.Utils.addEventListener(sList, hType, handler);
		
		// Set list position and visibilty.
		var slS = sList.style;	
		slS.width = listW + 'px';
		slS.position = 'absolute';
		slS.left = listX + 'px';
		slS.top = listY + 'px';
		slS.fontSize = (fontSize == null) ? '11px' : fontSize + 'px';
		slS.fontFamily = 'verdana';
		slS.visibility = visible;

		return sList;
	},

	updateSelectElement : function (listObject, dataProvider, selID) {
		if (listObject) {
			var index = (listObject.selectedIndex != -1) ? listObject.selectedIndex : 0;
			listObject.innerHTML = '';
			for (var i = 0, j = dataProvider.length; i < j; i++) {
				listObject.options[listObject.options.length] = new Option(dataProvider[i].text, dataProvider[i].value.toString());
			}
			if (typeof selID !== 'undefined' && selID !== null) {
				var indexID = parseInt(Z.Utils.arrayIndexOfObjectValue(dataProvider, 'value', selID), 10);
				if (indexID != -1) { index = indexID; }
			}
			var indexLast = listObject.options.length - 1;
			listObject.selectedIndex = (index <= indexLast) ? index : indexLast;
		}
	},
	
	getChildElementByID : function (container, id) {
		var targetElmt = null;
		for (var i = 0, j = container.childNodes.length; i < j; i++) {
			var currNode = container.childNodes[i];
			if (currNode.id == id) {
				targetElmt = currNode;
				return targetElmt;
			} else {
				targetElmt = Z.Utils.getChildElementByID(currNode, id);
				if (targetElmt !== null) { return targetElmt; }
			}				
		}
		return targetElmt;
	},
	
	getElementPosition : function (elmt) {
		var left = 0;
		var top = 0;
		var isFixed = this.getElementStyle(elmt).position == 'fixed';
		var offsetParent = this.getOffsetParent(elmt, isFixed);
		while (offsetParent) {
			left += elmt.offsetLeft;
			top += elmt.offsetTop;
			if (isFixed) {
				var psPt = this.getPageScroll();
				left += psPt.x;
				top += psPt.y;
			}
			elmt = offsetParent;
			isFixed = this.getElementStyle(elmt).position == 'fixed';
			offsetParent = this.getOffsetParent(elmt, isFixed);
		}
		return new this.Point(left, top);
	},

	getOffsetParent : function (elmt, isFixed) {
		if (isFixed && elmt != document.body) {
			return document.body;
		} else {
			return elmt.offsetParent;
		}
	},

	getElementSize : function (elmt) {
		return new this.Point(elmt.clientWidth, elmt.clientHeight);
	},

	getElementStyle : function (elmt) {
		if (elmt.currentStyle) {
			return elmt.currentStyle;
		} else if (window.getComputedStyle) {
			return window.getComputedStyle(elmt, '');
		} else {
			this.showMessage(this.getResource('ERROR_UNKNOWNELEMENTSTYLE'));
		}
	},

	getElementStyleProperty : function (elmt, styleProp) {
		if (window.getComputedStyle) {
			return window.getComputedStyle(elmt, null).getPropertyValue(styleProp);
		} else if (elmt.currentStyle) {
			return elmt.currentStyle[styleProp];
		} else {
			this.showMessage(this.getResource('ERROR_UNKNOWNELEMENTSTYLE'));
		}
	},

	getEventTargetCoords : function (event) {
		return getElementPosition(Z.Utils.target(event));
	},

	getFirstTouch : function (event) {
		var firstTouch = null;
		var touches = event.touches;
		var changed = event.changedTouches;
		if (typeof touches !== 'undefined') {
			firstTouch = touches[0];
		} else if (typeof changed !== 'undefined') {
			firstTouch = changed[0];
		}
		return firstTouch;
	},

	getMousePosition : function (event) {
		var x = 0;
		var y = 0;
		if (event.type == 'DOMMouseScroll' && Z.browser == Z.browsers.FIREFOX && Z.browserVersion < 3) {
			x = event.screenX;
			y = event.screenY;
		} else if (typeof event.pageX === 'number') {
			x = event.pageX;
			y = event.pageY;
		} else if (typeof event.clientX === 'number') {
			x = event.clientX + document.body.scrollLeft + document.documentElement.scrollLeft;
			y = event.clientY + document.body.scrollTop + document.documentElement.scrollTop;
		} else {
			this.showMessage(this.getResource('ERROR_UNKNOWNMOUSEPOSITION'));
		}
		return new this.Point(x, y);
	},

	getMouseScroll : function (event) {
		var delta = 0;
		if (typeof event.wheelDelta === 'number') {
			delta = event.wheelDelta;
		} else if (typeof event.detail === 'number') {
			delta = event.detail * -1;
		} else {
			this.showMessage(this.getResource('ERROR_UNKNOWNMOUSESCROLL'));
		}
		return delta ? delta / Math.abs(delta) : 0;
	},

	getPageScroll : function () {
		var x = 0;
		var y = 0;
		var docElmt = document.documentElement || {};
		var body = document.body || {};
		if (typeof window.pageXOffset === 'number') {
			x = window.pageXOffset;
			y = window.pageYOffset;
		} else if (body.scrollLeft || body.scrollTop) {
			x = body.scrollLeft;
			y = body.scrollTop;
		} else if (docElmt.scrollLeft || docElmt.scrollTop) {
			x = docElmt.scrollLeft;
			y = docElmt.scrollTop;
		}
		return new this.Point(x, y);
	},

	getScreenSize : function () {
		var x = screen.width;
		var y = screen.height;
		return new this.Point(x, y);		
	},

	getWindowSize : function () {
		var x = 0;
		var y = 0;
		var docElmt = document.documentElement || {};
		var body = document.body || {};
		if (typeof window.innerWidth === 'number') {
			x = window.innerWidth;
			y = window.innerHeight;
		} else if (docElmt.clientWidth || docElmt.clientHeight) {
			x = docElmt.clientWidth;
			y = docElmt.clientHeight;
		} else if (body.clientWidth || body.clientHeight) {
			x = body.clientWidth;
			y = body.clientHeight;
		} else {
			this.showMessage(this.getResource('ERROR_UNKNOWNWINDOWSIZE'));
		}
		return new this.Point(x, y);
	},

	Button : function (id, label, graphicPath, graphicUp, graphicOver, graphicDown, w, h, x, y, btnEvnt, btnEvntHndlr, tooltipResource, borderStyle, borderWidth, background, margin, padding, whiteSpace, cursor) {
		// Create button element.
		var button = Z.Utils.createContainerElement('span', id, 'inline-block', 'absolute', 'hidden', w, h, x, y, borderStyle, borderWidth, background, margin, padding, whiteSpace, cursor);

		if (!(Z.Utils.stringValidate(label))) {
			// Load images for each button state.
			graphicPath = Z.Utils.stringRemoveTrailingSlashCharacters(graphicPath);
			var imgUp = Z.Utils.createGraphicElement(graphicPath + '/' + graphicUp);
			var imgOver = Z.Utils.createGraphicElement(graphicPath + '/' + graphicOver);
			var imgDown = Z.Utils.createGraphicElement(graphicPath + '/' + graphicDown);
						
			// Set size and position of button images.			
			imgUp.style.width = imgOver.style.width = imgDown.style.width =  w;
			imgUp.style.height = imgOver.style.height = imgDown.style.height = h;
			imgUp.style.position = imgOver.style.position = imgDown.style.position = 'absolute';
			if (Z.browser == Z.browsers.FIREFOX && Z.browserVersion < 3) { imgUp.style.top = imgOver.style.top = imgDown.style.top = ''; }
			
			// Set size and position of button images. Do not explicitly set 'up' graphic visible
			// because this leads to button showing even if in CSS layer that is initially hidden.
			imgOver.style.visibility = imgDown.style.visibility = 'hidden';

			// Set image alt attribute for accessibility compliance.
			imgUp.alt = imgOver.alt = imgDown.alt = '';
			if (typeof tooltipResource !== 'undefined' && Z.Utils.stringValidate(tooltipResource)) {
				imgUp.alt = Z.Utils.getResource(tooltipResource);
			}

			// Add images to button.
			button.appendChild(imgUp);
			button.appendChild(imgOver);
			button.appendChild(imgDown);
			
		} else {
			var textNode = document.createTextNode(label);
			button.appendChild(Z.Utils.createCenteredElement(textNode));
			Z.Utils.setTextNodeStyle(textNode, 'black', 'verdana', '13px', 'none', 'normal', 'normal', 'normal', 'normal', '1em', 'center', 'none');
		}
		
		// Prevent graphic dragging, event bubbling, menu display, label text selection.
		Z.Utils.addEventListener(button, 'mousedown', Z.Utils.preventDefault);
		Z.Utils.addEventListener(button, 'mouseover', Z.Utils.stopPropagation);
		Z.Utils.addEventListener(button, 'mousedown', Z.Utils.stopPropagation);
		Z.Utils.addEventListener(button, 'mouseup', Z.Utils.stopPropagation);
		Z.Utils.addEventListener(button, 'mouseout', Z.Utils.stopPropagation);
		if (typeof imageUp !== 'undefined') {
			Z.Utils.addEventListener(imgUp, 'contextmenu', Z.Utils.preventDefault);
			Z.Utils.addEventListener(imgOver, 'contextmenu', Z.Utils.preventDefault);
			Z.Utils.addEventListener(imgDown, 'contextmenu', Z.Utils.preventDefault);
			//imgUp.oncontextmenu = Z.Utils.preventDefault; // DEV NOTE: Ineffective on IE.
		}
		Z.Utils.addEventListener(button, "touchstart", Z.Utils.preventDefault);
		Z.Utils.addEventListener(button, "touchend", Z.Utils.preventDefault);
		Z.Utils.addEventListener(button, "touchcancel", Z.Utils.preventDefault);
		if (!(Z.Utils.stringValidate(label))) {
			Z.Utils.disableTextInteraction(textNode);
			Z.Utils.addEventListener(button, 'contextmenu', Z.Utils.preventDefault);
		}
			
		// Set tooltip visibility per optional parameter.
		if (Z.tooltipsVisible && Z.Utils.stringValidate(tooltipResource)) { button.title = Z.Utils.getResource(tooltipResource); }

		// Return button with event handler enabled. 
		Z.Utils.setButtonHandler(button, btnEvnt, btnEvntHndlr);
		this.elmt = button;
	},

	buttonSize : function (targetBtn, w, h) {
		var btnS = targetBtn.style;			
		btnS.width = w + 'px';
		btnS.height = h + 'px';		
		var iU = targetBtn.firstChild;
		var iO = targetBtn.childNodes[1];
		var iD = targetBtn.childNodes[2];
		if (iU && iO && iD) {
			iU.style.width = iO.style.width = iD.style.width = w + 'px';
			iU.style.height = iO.style.height = iD.style.height = w + 'px';
		}
	},
	
	setButtonDefaults : function (targetBtn) {
		Z.Utils.clearButtonSettings(targetBtn);
		Z.Utils.setButtonState(targetBtn, 'up');
		Z.Utils.setButtonHandler(targetBtn, 'mouseover', Z.Toolbar.buttonEventsHandler);
	},
		
	clearButtonSettings : function (targetBtn) {
		var iU = targetBtn.firstChild;
		var iO = targetBtn.childNodes[1];
		var iD = targetBtn.childNodes[2];
		if (iU && iO && iD) {
			iU.style.visibility = iO.style.visibility = iD.style.visibility = 'hidden';
			Z.Utils.removeEventListener(iU, 'mouseover', Z.Toolbar.buttonEventsHandler);
			Z.Utils.removeEventListener(iO, 'mousedown', Z.Toolbar.buttonEventsHandler);
			Z.Utils.removeEventListener(iO, 'mouseout', Z.Toolbar.buttonEventsHandler);
			Z.Utils.removeEventListener(iD, 'mouseup', Z.Toolbar.buttonEventsHandler);
			Z.Utils.removeEventListener(targetBtn, 'touchstart', Z.Toolbar.buttonEventsHandler);
			Z.Utils.removeEventListener(targetBtn, 'touchend', Z.Toolbar.buttonEventsHandler);
			Z.Utils.removeEventListener(targetBtn, 'touchcancel', Z.Toolbar.buttonEventsHandler);
		}	
		Z.Utils.removeEventListener(targetBtn, 'mouseover', Z.Toolbar.buttonEventsHandler);
		Z.Utils.removeEventListener(targetBtn, 'mousedown', Z.Toolbar.buttonEventsHandler);
		Z.Utils.removeEventListener(targetBtn, 'mouseout', Z.Toolbar.buttonEventsHandler);
		Z.Utils.removeEventListener(targetBtn, 'mouseup', Z.Toolbar.buttonEventsHandler);
	},
	
	setButtonState : function (targetBtn, state) {
		var graphic = (state == 'up') ? targetBtn.firstChild : (state == 'down') ? targetBtn.childNodes[1] : targetBtn.childNodes[2];
		if (graphic) { graphic.style.visibility = 'visible'; }
	},
	
	setButtonHandler : function (target, btnEvnt, btnEvntHndlr) {
		// Allow for button with graphics or label, context as pc or mobile device, and event up, over, or down state relevant.
		
		var targetEventHandler = (btnEvntHndlr !== 'undefined') ? btnEvntHndlr : Z.Toolbar.buttonEventsHandler;
		var mouseEvent = (btnEvnt !== 'undefined') ? btnEvnt : 'mouseover';
		var touchEvent = (btnEvnt == 'mousedown') ? 'touchstart' : 'touchend';
		var pointerEvent = (btnEvnt == 'mousedown') ? 'MSPointerDown' : 'MSPointerUp';
		
		// MSPointer event support to follow.
		//targetEvent = (window.navigator.msPointerEnabled) ? pointerEvent : (Z.touchSupport) ? touchEvent : mouseEvent;
		
		// Support touch and mouse events and prevent touch events from simulating mouse events and creating duplicate function calls.
		//targetEvent = (Z.touchSupport) ? touchEvent : mouseEvent;
		
		var target = target;
		if (btnEvnt == 'mouseover' && typeof target.firstChild !== 'undefined') {
			target = target.firstChild;
		} else if (btnEvnt == 'mousedown' && typeof target.childNodes[1] !== 'undefined') {
			//target = target.childNodes[1];
		} else if (btnEvnt == 'mouseup' && typeof target.childNodes[2] !== 'undefined') {
			target = target.childNodes[2];
		} else if (btnEvnt == 'mouseout' && typeof target.childNodes[1] !== 'undefined') {
			target = target.childNodes[1];
		}
		
		// Support touch and mouse events and prevent touch events from simulating mouse events and creating duplicate function calls.
		//Z.Utils.addEventListener(target, targetEvent, targetEventHandler);
		Z.Utils.addEventListener(target, touchEvent, targetEventHandler);
		Z.Utils.addEventListener(target, mouseEvent, targetEventHandler);
	},

	Graphic : function (id, graphicPath, graphic, w, h, x, y, altResource) {
		// Load image for graphic.
		graphicPath = Z.Utils.stringRemoveTrailingSlashCharacters(graphicPath);
		var graphicPathFull = (graphic) ? graphicPath + '/' + graphic : graphicPath;
		var img = Z.Utils.createGraphicElement(graphicPathFull);
		var igS = img.style;
		igS.width = w;
		igS.height = h;

		// Set image alt attribute for accessibility compliance.
		if (typeof altResource !== 'undefined' && Z.Utils.stringValidate(altResource)) {
			img.alt = Z.Utils.getResource(altResource);
		} else {
			img.alt = '';
		}

		// Create graphic element and add image to it.
		var graphic = Z.Utils.createContainerElement('span', id, 'inline-block', 'absolute', 'hidden', w, h, x, y, 'none', '0px', 'transparent none', '0px', '0px', 'normal');
		graphic.appendChild(img);
		this.elmt = graphic;

		// Prevent graphic dragging and disable context menu.
		Z.Utils.addEventListener(img, 'mousedown', Z.Utils.preventDefault);
		Z.Utils.addEventListener(img, 'touchstart', Z.Utils.preventDefault);
		Z.Utils.addEventListener(img, 'contextmenu', Z.Utils.preventDefault);
	},

	createGraphicElement : function (imageSrc) {			
		var gImg = this.createContainerElement('img');
		var gElmt = null;
		if (Z.browser == Z.browsers.IE && Z.browserVersion < 7) {
			gElmt = this.createContainerElement('span', null, 'inline-block');
			gImg.onload = function () {
				gElmt.style.width = gElmt.style.width || gImg.width + 'px';
				gElmt.style.height = gElmt.style.height || gImg.height + 'px';
				gImg.onload = null;
				gImg = null;
			};
			gElmt.style.filter = 'progid:DXImageTransform.Microsoft.AlphaImageLoader(src="' + imageSrc + '", sizingMethod="scale")';
		} else {
			gElmt = gImg;
			gElmt.src = imageSrc;
		}
		return gElmt;
	},

	graphicSize : function (targetGphc, w, h) {
			var gS = targetGphc.style;
			gS.width = w + 'px';
			gS.height = h + 'px';
			var img = targetGphc.firstChild;
			var imgS = img.style;
			imgS.width = w + 'px';
			imgS.height = h + 'px';
	},

	Point : function (x, y) {
		this.x = typeof x === 'number' ? x : 0;
		this.y = typeof y === 'number' ? y : 0;
	},

	Point3D : function (x, y, z) {
		this.x = typeof x === 'number' ? x : 0;
		this.y = typeof y === 'number' ? y : 0;
		this.z = typeof z === 'number' ? z : 0;
	},

	Range : function (start, end) {
		this.start = typeof start === 'number' ? start : 0;
		this.end = typeof end === 'number' ? end : 0;
	},

	
	
	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
	//:::::::::::::::::::::::: STRING & STYLE UTILITY FUNCTIONS :::::::::::::::::::::::::::
	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::

	stringValidate : function (value) {
		return (typeof value !== 'undefined' && value !== null && value !== '' && value !== 'null'); // Final check for 'null' string value added for XML uses.
	},
	
	// DEV NOTE: Apply to annotation XML text after 'escape' method to replace spaces and keep saved XML readable.
	stringReadable : function (stringToModify) {
		var stringToReplace;
		var regularExpression;
		var stringToInsert;
		var modifiedString;

		// DEV NOTE: replace single quotes (apostrophes).
		stringToReplace = "%20";
		regularExpression = new RegExp(stringToReplace, "g"); 
		stringToInsert = " ";
		modifiedString = stringToModify.replace(regularExpression, stringToInsert);

		// DEV NOTE: to replace other characters, replicate four preceeding code lines here:

		return modifiedString;
	},
	
	stringLowerCaseFirstLetter : function (string) {
	    return string.charAt(0).toLowerCase() + string.slice(1);
	},

	stringUpperCaseFirstLetter : function (string) {
	    return string.charAt(0).toUpperCase() + string.slice(1);
	},
	
	stringMultiply : function (str, num) {
		var i = Math.ceil(Math.log(num) / Math.LN2);
		var result = str;
		do {
			result += result;
		} while (0 < --i);
		return result.slice(0, str.length * num);
	},

	stringRemoveTrailingSlashCharacters : function (stringToClean) {
		var stringCleaned = (stringToClean.slice(-1, stringToClean.length) == '/') ? stringToClean.slice(0, stringToClean.length-1) : stringToClean;
		// Next line removed to allow for leading slash signifying root context.
		//stringCleaned = (stringToClean.slice(0, 1) == '/') ? stringToClean.slice(1, stringToClean.length) : stringToClean;
		return stringCleaned;
	},

	stringRemoveTabAndLineWrapCharacters : function (stringToClean) {
		var stringCleaned = stringToClean.replace(/\n/g, '');
		stringCleaned = stringCleaned.replace(/\r/g, '');
		stringCleaned = stringCleaned.replace(/\t/g, '');
		return stringCleaned;
	},

	stringUnescapeAmpersandCharacters : function (stringToClean) {
		var stringCleaned = stringToClean.replace(/\n/g, '');
		stringCleaned = stringCleaned.replace(/&#38;/g, '&');
		stringCleaned = stringCleaned.replace(/&#038;/g, '&');
		stringCleaned = stringCleaned.replace(/&amp;/g, '&');
		return stringCleaned;
	},
	
	setTextAreaStyle : function (textBox, color, fontFamily, fontSize, fontSizeAdjust, fontStyle, fontStretch, fontVariant, fontWeight, lineHeight, textAlign, textDecoration, padding) {
		var tStyle = textBox.firstChild.style;
		tStyle.color = color;
		tStyle.fontFamily = fontFamily;
		tStyle.fontSize = fontSize;
		tStyle.fontSizeAdjust = fontSizeAdjust;
		tStyle.fontStyle = fontStyle;
		tStyle.fontStretch = fontStretch;
		tStyle.fontVariant = fontVariant;
		tStyle.fontWeight = fontWeight;
		tStyle.lineHeight = lineHeight;
		tStyle.textAlign = textAlign;
		tStyle.textDecoration = textDecoration;
		tStyle.padding = padding;
	},
	
	setTextNodeStyle : function (textNode, color, fontFamily, fontSize, fontSizeAdjust, fontStyle, fontStretch, fontVariant, fontWeight, lineHeight, textAlign, textDecoration) {
		var tStyle = textNode.parentNode.style;
		tStyle.color = color;
		tStyle.fontFamily = fontFamily;
		tStyle.fontSize = fontSize;
		tStyle.fontSizeAdjust = fontSizeAdjust;
		tStyle.fontStyle = fontStyle;
		tStyle.fontStretch = fontStretch;
		tStyle.fontVariant = fontVariant;
		tStyle.fontWeight = fontWeight;
		tStyle.lineHeight = lineHeight;
		tStyle.textAlign = textAlign;
		tStyle.textDecoration = textDecoration;
	},
	
	stringValidateColorValue : function (value) {
		if (!Z.Utils.stringValidate(value)) { value = '#000000'; }
		if (value.indexOf('#') != 0) { value = '#' + value; }
		return value;
	},



	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
	//:::::::::::::::::::::::::::::::: XML & JSON UTILITY FUNCTIONS ::::::::::::::::::::::::::::::::::
	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::

	xmlConvertTextToDoc : function (xmlText) {
		var xmlDoc = null;
		if (window.ActiveXObject) {
			try {
				xmlDoc = new ActiveXObject('Microsoft.XMLDOM');
				xmlDoc.async = false;
				xmlDoc.loadXML(xmlText);
			} catch (e) {
				this.showMessage(e.name + this.getResource('ERROR_CONVERTINGXMLTEXTTODOC') + e.message);
			}
		} else if (window.DOMParser) {
			try {
				var parser = new DOMParser();
				xmlDoc = parser.parseFromString(xmlText, 'text/xml');
			} catch (e) {
				this.showMessage(e.name + this.getResource('ERROR_CONVERTINGXMLTEXTTODOC') + e.message);
			}
		} else {
			this.showMessage(this.getResource('ERROR_XMLDOMUNSUPPORTED'));
		}
		return xmlDoc;
	},

	xmlConvertDocToText : function (xmlDoc) {
		var xmlText = null;
		if (window.ActiveXObject) {
			try {
				xmlText = xmlDoc.xml;
			} catch (e) {
				this.showMessage(e.name + this.getResource('ERROR_CONVERTINGXMLDOCTOTEXT') + e.message);
			}
		} else if (window.DOMParser) {
			try {
				xmlText = (new XMLSerializer()).serializeToString(xmlDoc);
			} catch (e) {
				this.showMessage(e.name + this.getResource('ERROR_CONVERTINGXMLDOCTOTEXT') + e.message);
			}
		} else {
			this.showMessage(this.getResource('ERROR_XMLDOMUNSUPPORTED'));
		}
		return xmlText;
	},

	// This is a not a generic JSON to XML conversion function.  It is tailored to the objects in this application (CDATA not currently supported).
	jsonConvertObjectToXMLText : function (jsonObject) {			
		var convertToXML = function (pValue, pName) {
			var xmlNew = '';
			if (pValue instanceof Array) {
				for (var i = 0, j = pValue.length; i < j; i++) {
					xmlNew += convertToXML(pValue[i], pName) + '\n';
				}
			} else if (typeof pValue === 'object') {
				var hasChild = false;
				xmlNew += '<' + pName;
				for (var propName in pValue) {
					if (typeof pValue[propName] !== 'object') {
						xmlNew += ' ' + propName + '=\"' + pValue[propName].toString() + '\"';
					} else {
						hasChild = true;
					}
				}
				// DEV NOTE: workaround for 'object' test causing redundant close.
				xmlNew += '>'; //xmlNew += hasChild ? '>' : '/>';
				if (hasChild) {
					for (var propName in pValue) {
						if (propName == '#text') {
							xmlNew += pValue[propName];
						} else if (typeof pValue[propName] === 'object') {
							xmlNew += convertToXML(pValue[propName], propName);
						}
					}
				}
				xmlNew += '</' + pName + '>';
			} else {
				xmlNew += '<' + pName + '>' + pValue.toString() +  '</' + pName + '>';
			}
			return xmlNew;
		}, xmlNew='';
																		
		for (var propName in jsonObject) {
			xmlNew += convertToXML(jsonObject[propName], propName);
		}
		
		var xmlOut = xmlNew.replace(/\t|\n/g, '');

		// Debug option: Compare values loaded and converted.
		//console.log('JSON object in: ' + JSON.stringify(jsonObject, null, ' '));
		//console.log('XML out: ' + xmlOut);
		
		return xmlOut;
	},
	
	// This is a not a generic XML to JSON conversion function.  It is tailored to the objects in this application (CDATA not currently supported).
	jsonConvertXMLTextToJSONText : function (xmlIn) {
	
		var Converter = {
		
			convertToObject : function (xml) {
				var cvrtObj = {};
				if (xml.nodeType == 1) {
					if (xml.attributes.length) {
						for (var i = 0, j = xml.attributes.length; i < j; i++) {
							cvrtObj[xml.attributes[i].nodeName] = (xml.attributes[i].nodeValue||'').toString();
						}
					}
					if (xml.firstChild) {
						var textChild = 0, hasElementChild = false;
						for (var n = xml.firstChild; n; n = n.nextSibling) {
							if (n.nodeType == 1) {
								hasElementChild = true;
							} else if (n.nodeType == 3 && n.nodeValue.match(/[^ \f\n\r\t\v]/)) {
								textChild++;
							}
						}
						if (hasElementChild) {
							if (textChild < 2) {
								Converter.reduceWhitespace(xml);
								for (var n = xml.firstChild; n; n = n.nextSibling) {
									if (n.nodeType == 3) {
										cvrtObj['#text'] = Converter.escapeMinimal(n.nodeValue);
									} else if (cvrtObj[n.nodeName]) {
										if (cvrtObj[n.nodeName] instanceof Array) {
											cvrtObj[n.nodeName][cvrtObj[n.nodeName].length] = Converter.convertToObject(n);
										} else {
											cvrtObj[n.nodeName] = [cvrtObj[n.nodeName], Converter.convertToObject(n)];
										}
									} else {
										cvrtObj[n.nodeName] = Converter.convertToObject(n);
									}
								}
							} else {
								if (!xml.attributes.length) {
									cvrtObj = Converter.escapeMinimal(Converter.innerXML(xml));
								} else {
									cvrtObj['#text'] = Converter.escapeMinimal(Converter.innerXML(xml));
								}
							}
						} else if (textChild) {
							if (!xml.attributes.length) {
								cvrtObj = Converter.escapeMinimal(Converter.innerXML(xml));
							} else {
								cvrtObj['#text'] = Converter.escapeMinimal(Converter.innerXML(xml));
							}
						}
					}
					if (!xml.attributes.length && !xml.firstChild) {
						cvrtObj = null;
					}
				} else if (xml.nodeType == 9) {
					cvrtObj = Converter.convertToObject(xml.documentElement);
				} else {
					alert('This node type not supported : ' + xml.nodeType);
				}
				return cvrtObj;
			},

			convertToJSONText : function (cvrtObj, name) {
				var jsonTxt = name ? ('\"' + name + '\"') : '';
				if (cvrtObj instanceof Array) {
					for (var i = 0, n = cvrtObj.length; i < n; i++) {
						cvrtObj[i] = Converter.convertToJSONText(cvrtObj[i], '', '\t');
					}
					jsonTxt += (name ? ':[' : '[') + (cvrtObj.length > 1 ? ('\n' + '\t' + cvrtObj.join(',\n' + '\t') + '\n') : cvrtObj.join('')) + ']';
				} else if (cvrtObj == null) {
					jsonTxt += (name && ':') + 'null';
				} else if (typeof(cvrtObj) === 'object') {
					var arrJTxt = [];
					for (var m in cvrtObj) {
						arrJTxt[arrJTxt.length] = Converter.convertToJSONText(cvrtObj[m], m, '\t');
					}
					jsonTxt += (name ? ':{' : '{') + (arrJTxt.length > 1 ? ('\n' + '\t' + arrJTxt.join(',\n' + '\t') + '\n') : arrJTxt.join('')) + '}';
				} else if (typeof(cvrtObj) == 'string') {
					jsonTxt += (name && ':') + '\"' + cvrtObj.toString() + '\"';
				} else {
					jsonTxt += (name && ':') + cvrtObj.toString();
				}
				return jsonTxt;
			},
		      
			reduceWhitespace : function (xmlToReduce) {
				xmlToReduce.normalize();
				for (var n = xmlToReduce.firstChild; n; ) {
					if (n.nodeType == 3) {
						if (!n.nodeValue.match(/[^ \f\n\r\t\v]/)) {
							var nxt = n.nextSibling;
							xmlToReduce.removeChild(n);
							n = nxt;
						} else {
							n = n.nextSibling;
						}
					} else if (n.nodeType == 1) {
						Converter.reduceWhitespace(n);
						n = n.nextSibling;
					} else {
						n = n.nextSibling;
					}
				}
				return xmlToReduce;
			},

			escapeMinimal : function (content) {
				return content.replace(/[\\]/g, '\\\\').replace(/[\"]/g, '\\"').replace(/[\n]/g, '\\n').replace(/[\r]/g, '\\r');
			},

			innerXML : function (node) {
				var toXML = '';
				if ('innerHTML' in node) {
					toXML = node.innerHTML;
				} else {
					var asXML = function (n) {
						var toXML = '';
						if (n.nodeType == 1) {
							toXML += '<' + n.nodeName;
							for (var i = 0, j = n.attributes.length; i < j; i++) {
								toXML += ' ' + n.attributes[i].nodeName + '=\'' + (n.attributes[i].nodeValue||'').toString() + '\'';
							}
							if (n.firstChild) {
								toXML += '>';
								for (var childNode = n.firstChild; childNode; childNode = childNode.nextSibling) {
									toXML += asXML(childNode);
								}
								toXML += '</' + n.nodeName + '>';
							} else {
								toXML += '/>';
							}
						} else if (n.nodeType == 3) {
							toXML += n.nodeValue;
						}
						return toXML;
					};
					for (var childNode = node.firstChild; childNode; childNode = childNode.nextSibling) {
						toXML += asXML(childNode);
					}
				}
				return toXML;
			}
		};
		   
		if (xmlIn.nodeType == 9) {
			xml = xml.documentElement;
		}
		
		var jsonText = Converter.convertToJSONText(Converter.convertToObject(Converter.reduceWhitespace(xmlIn)), xmlIn.nodeName, '\t');
		jsonTextOut = '{\n' + '  ' + ('  ' ? jsonText.replace(/\t/g, '  ') : jsonText.replace(/\t|\n/g, '')) + '\n}';
	
		// Debug option: Compare values loaded and converted.
		//console.log('XML text in: \n' + Z.Utils.xmlConvertDocToText(xmlIn));
		//console.log('JSON text out: \n' + jsonTextOut);

		return jsonTextOut;
	},
	
	

	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
	//::::::::::::::::::::::::::::::::: ARRAY UTILITY FUNCTIONS ::::::::::::::::::::::::::::::
	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::

	// Deletes all elements. Note that arr = []; creates new empty array and leaves any referenced original 
	// array unchanged. Also note that this approach performs up to 10x faster than arr.length = 0;
	arrayClear : function (arr) {
		if (arr) {
			while(arr.length > 0) {
			    arr.pop();
			}
		}
	},
	
	arrayIndexOf : function (arr, obj, fromIndex) {
		if (!fromIndex) {
			fromIndex = 0;
		} else if (fromIndex < 0) {
			fromIndex = Math.max(0, arr.length + fromIndex);
		}
		for (var i = fromIndex, j = arr.length; i < j; i++) {
			if (arr[i] === obj) { return i; }
		}
		return -1;
	},

	arrayIndexOfObjectValue : function (arr, subobj, obj, fromIndex) {
		if (typeof arr !== 'undefined') {
			if (!fromIndex) {
				fromIndex = 0;
			} else if (fromIndex < 0) {
				fromIndex = Math.max(0, arr.length + fromIndex);
			}
			for (var i = fromIndex, j = arr.length; i < j; i++) {
				if (arr[i][subobj] === obj) { return i; }
			}
		}
		return -1;
	},

	arrayIndexOfObjectTwoValues : function (arr, subobj, obj, fromIndex, subobj2, obj2) {
		if (typeof arr !== 'undefined') {
			if (!fromIndex) {
				fromIndex = 0;
			} else if (fromIndex < 0) {
				fromIndex = Math.max(0, arr.length + fromIndex);
			}
			for (var i = fromIndex, j = arr.length; i < j; i++) {
				if (arr[i][subobj] === obj) {
					if (arr[i][subobj2].toString() === obj2.toString()) { return i; }
				}
			}
		}
		return -1;
	},
	
	arrayIndexOfSubstring : function (arr, obj, fromIndex) {
		if (!fromIndex) {
			fromIndex = 0;
		} else if (fromIndex < 0) {
			fromIndex = Math.max(0, arr.length + fromIndex);
		}
		for (var i = fromIndex, j = arr.length; i < j; i++) {
			if (arr[i].indexOf(obj) != -1) { return i; }
		}
		return -1;
	},

	arrayIndexOfObjectValueSubstring : function (arr, subobj, obj, fromIndex, caseInsensitive) {
		if (!fromIndex) {
			fromIndex = 0;
		} else if (fromIndex < 0) {
			fromIndex = Math.max(0, arr.length + fromIndex);
		}
		for (var i = fromIndex, j = arr.length; i < j; i++) {
			if (caseInsensitive) {
				if (arr[i][subobj].toLowerCase().indexOf(obj) != -1) { return i; }
			} else {
				if (arr[i][subobj].indexOf(obj) != -1) { return i; }
			}
		}
		return -1;
	},

	// This function requires sorted arrays, each without duplicate values.
	arrayIntersect : function (a1, a2) {
		var elmt1, elmt2, found;
		var a3 = [];
		for (var i = 0, j = a1.length; i < j; i++) {
			elmt1 = a1[i];
			found = false;
			for (var k=0, m = a2.length; (k < m) && (elmt1 >= (elmt2 = a2[k])); k++) {
				if (elmt2 == elmt1) {
					found = true;
					break;
				}
			}
			if (found) { a3[a3.length] = a1[i]; }
		}
		return a3;
	},
	
	arrayMap : function (arr, fxn) {
		var arrOut = [];
		if (Z.arrayMapSupported) {
			arrOut = arr.map(fxn);
		} else {
			for(var i = 0, j = arr.length; i < j; i++) { 
				arrOut[i] = fxn(arr[i]);
	   		}
		}
		return arrOut;
	},

	arraySplice : function (arr, iStart, iLength) {
		if (Z.arraySpliceSupported) {
			if (arguments.length > 3) {
				for (var i = 3, j = arguments.length; i < j; i++) {
					arr.splice(iStart, iLength, arguments[i]);
				}
			} else {
				arr.splice(iStart, iLength);
			}
		} else {
			if (iLength < 0) { iLength = 0; }
			var aInsert = [];
			if (arguments.length > 3) {
				for (var i = 3, j = arguments.length; i < j; i++) { aInsert[aInsert.length] = arguments[i]; }
			}
			var aHead = Z.Utils.arraySubarray(arr, 0, iStart);
			var aDelete = Z.Utils.arraySubarrayLen(arr, iStart, iLength);
			var aTail = Z.Utils.arraySubarray(arr, iStart + iLength);
			var aNew = aHead.concat(aInsert, aTail);
			arr.length = 0;
			for (var i = 0, j = aNew.length; i < j; i++) { arr[arr.length] = aNew[i]; }
			arr = aDelete;
		}
		return arr;
	},

	arraySubarraySimple : function (start, end) {
		return this.slice(start, end);
	},

	arraySortNumericAscending : function (arr, a, b) {
		arr.sort( function (a,b) { return a-b; } );
		return arr; // Fail-safe for empty arr.
	},

	arraySortNumericDescending : function (arr, a, b) {
		arr.sort( function (a,b) { return b-a; } );
		return arr; // Fail-safe for empty arr.
	},

	arraySortByObjectValue : function (arr, subobj, a, b) {
		arr.sort( function (a,b) { return a[subobj] > b[subobj]; } );
		return arr; // Fail-safe for empty arr.
	},

	arraySubarray : function (arr, iIndexA, iIndexB ) {
		if (iIndexA < 0) { iIndexA = 0; }
		if (!iIndexB || iIndexB > arr.length) { iIndexB = arr.length; }
		if (iIndexA == iIndexB) { return []; }
		var aReturn = [];
		for (var i = iIndexA; i < iIndexB; i++) {
			aReturn[aReturn.length] = arr[i];
		}
		return aReturn;
	},

	arraySubarrayLen : function (arr, iStart, iLength) {
		if (iStart >= arr.length || (iLength && iLength <= 0)) {
			return [];
		} else if (iStart < 0) {
			if (Math.abs(iStart) > arr.length) iStart = 0;
			else iStart = arr.length + iStart;
		}
		if (!iLength || iLength + iStart > arr.length) { iLength = arr.length - iStart; }
		var aReturn = [];
		for (var i = iStart; i < iStart + iLength; i++) {
			aReturn[aReturn.length] = arr[i];
		}
		return aReturn;
	},

	// This function requires sorted arrays, each without duplicate values.
	arraySubtract : function (a1, a2) {
		var aReturn = a1.slice(0);
		for (var i = 0, j = aReturn.length; i < j; i++) {
			var elmt1 = aReturn[i];
			var found = false;
			for (var k = 0, m = a2.length; (k < m) && (elmt1 >= (elmt2 = a2[k])); k++) {
				if (elmt2 == elmt1) {
					found = true;
					break;
				}
			}
			if (found) { aReturn = Z.Utils.arraySplice(aReturn, i--, 1); }
		}
		return aReturn;
	},
	
	arrayToArrayOfStrings : function (inputArr) {
		var outputArr = [];
		for (var i = 0, j = inputArr.length; i < j; i++) {
			outputArr[i] = !(typeof inputArr[i] === 'undefined' || inputArr[i] == 'undefined' || inputArr[i] === null) ? inputArr[i].toString() : '';
		}
		return outputArr;
	},

	// This function requires a sorted array.
	arrayUnique : function (arr) {
		for (var i = 1;i < arr.length;) {
			if (arr[i-1] == arr[i]) {
				arr = Z.Utils.arraySplice(arr, i, 1);
			} else{
				i++;
			}
		}
		return arr;
	},

	// This function requires a sorted array.
	arrayUniqueByObjectValue : function (arr, subobj) {
		if (typeof arr !== 'undefined') {
			for (var i = 1;i < arr.length;) {
				if (arr[i-1][subobj] == arr[i][subobj]) {
					arr = Z.Utils.arraySplice(arr, i, 1);
				} else{
					i++;
				}
			}
		}
		return arr;
	},
	
	
	
	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
	//::::::::::::::::::::::::::::: MEASURING UTILITY FUNCTIONS :::::::::::::::::::::::::::
	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
		
	calculatePointsDistance : function (x1, y1, x2, y2) {
		return Math.sqrt((x1 -= x2) * x1 + (y1 -= y2) * y1);

		// DEV NOTE: Alternative implementation:
		//return Math.sqrt(Math.pow(x1 - x2, 2) + Math.pow(y1 - y2, 2));
	},
	
	
	
	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
	//:::::::::: SCREEN MODE, ROTATION, & TRANSLATION UTILITY FUNCTIONS ::::::::::
	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
	
	fullScreenView : function (element, fullScreen, escaped) {
		// DEV NOTE: Watch for capitalization changes in specification and implementation: 'Fullscreen' vs 'FullScreen'.
		if (typeof escaped === 'undefined' || escaped === null) { var escaped = false; }
		
		if (fullScreen) {
			var docElm = document.documentElement;
			if(docElm.requestFullScreen) {
				element.requestFullScreen();
				Z.Utils.addEventListener(document, 'fullscreenchange', Z.Viewport.fullScreenEscapeHandler);
			} else if(docElm.mozRequestFullScreen) {
				element.mozRequestFullScreen();
				Z.Utils.addEventListener(document, 'mozfullscreenchange', Z.Viewport.fullScreenEscapeHandler);
			} else if(docElm.webkitRequestFullScreen) {
				// DEV NOTE: Element.ALLOW_KEYBOARD_INPUT parameter blocks fullscreen mode 
				// in some versions of Chrome and Safari. Testing for failed mode change allows second 
				// call without parameter in Safari but this workaround is not effective in Chrome.
				element.webkitRequestFullScreen();
				Z.Utils.addEventListener(document, 'webkitfullscreenchange', Z.Viewport.fullScreenEscapeHandler);
			} else if(docElm.msRequestFullscreen) {				
				element.msRequestFullscreen();	
				Z.Utils.addEventListener(document, 'MSFullscreenChange', Z.Viewport.fullScreenEscapeHandler);
			}
			
		} else {
			if(document.cancelFullScreen) {
				if (!escaped) { document.cancelFullScreen(); }
				Z.Utils.removeEventListener(document, 'fullscreenchange', Z.Viewport.fullScreenEscapeHandler);
			} else if(document.msExitFullscreen) {
				if (!escaped) { document.msExitFullscreen(); }
				Z.Utils.removeEventListener(document, 'MSFullscreenChange', Z.Viewport.fullScreenEscapeHandler);
			} else if(document.mozCancelFullScreen) {
				if (!escaped) { document.mozCancelFullScreen(); }
				Z.Utils.removeEventListener(document, 'mozfullscreenchange', Z.Viewport.fullScreenEscapeHandler);
			} else if(document.webkitCancelFullScreen) {
				if (!escaped) { document.webkitCancelFullScreen(); }
				Z.Utils.removeEventListener(document, 'webkitfullscreenchange', Z.Viewport.fullScreenEscapeHandler);
			}
		}
	},
	
	rotatePoint : function (x, y, rotDegs) {
		var degToRad = Math.PI / 180;
		var rotRads = -rotDegs * degToRad;
		var newX = x * Math.cos(rotRads) - y * Math.sin(rotRads);
		var newY = x * Math.sin(rotRads) + y * Math.cos(rotRads);
		return new Z.Utils.Point(newX, newY);
	},

	rotateElement : function (displayS, r, override) {
		// DEV NOTE: Condition below is workaround for Safari mispositioning of hotspot captions after application of this method. This workaround only addresses unrotated displays.
		// Override ensures first condition does not block rotation of Navigator image as its r will equal Z.imageR because it is always catching up to main display.
		if (r != Z.imageR || override) {			
			var tranString = 'rotate(' + r.toString() + 'deg)';
			displayS.transform = tranString; // Standard.
			displayS.msTransform = tranString; // IE9.
			displayS.mozTransform = tranString; // Firefox.
			displayS.webkitTransform = tranString; // Chrome & Safari.
			displayS.oTransform = tranString; // Opera.
		}
	},

	getDisplayPositionRotated : function (displayS, r) {
		// Need corner coordinates for upper left (0), bottom left (90), bottom right (180) or top right (270).
		if (typeof r === 'undefined' || r === null) { r = Z.imageR; }
		if (r < 0) { r += 360; } // Ensure positive values.

		var wH = parseFloat(displayS.width) / 2;
		var hH = parseFloat(displayS.height) / 2;
		var rotate = Z.Utils.rotatePoint;

		var newPt = new Z.Utils.Point(0, 0);
		if (r != 0) {
			if (r == 90) {
				newPt = rotate(-wH, hH, -r);
			} else if (r == 180) {
				newPt = rotate(wH, hH, -r);
			} else if (r == 270) {
				newPt = rotate(wH, -hH, -r);
			}
			newPt.x += wH;
			newPt.y += hH;
		}

		return new Z.Utils.Point(newPt.x, newPt.y);
	},

	translateElement : function (displayS, x, y) {
		var tranString = 'translate(' + x.toString() + 'px,' + y.toString() +'px)';
		displayS.transform = tranString; // Standard.
		displayS.msTransform = tranString; // IE9.
		displayS.mozTransform = tranString; // Firefox.
		displayS.webkitTransform = tranString; // Chrome & Safari.
		displayS.oTransform = tranString; // Opera.
	},
	
	

	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
	//::::::::::::::::::::::::::::::::: ZIF UTILITY FUNCTIONS :::::::::::::::::::::::::::::::::
	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::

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

		do { // Pack three octets into four hexets.
		    o1 = data[i++];
		    o2 = data[i++];
		    o3 = data[i++];
		    bits = o1 << 16 | o2 << 8 | o3;
		    h1 = bits >> 18 & 0x3f;
		    h2 = bits >> 12 & 0x3f;
		    h3 = bits >> 6 & 0x3f;
		    h4 = bits & 0x3f;

		    // Use hexets to index into b64, and append result to encoded string.
		    tmp_arr[ac++] = b64.charAt(h1) + b64.charAt(h2) + b64.charAt(h3) + b64.charAt(h4);
		} while (i < data.length);

		enc = tmp_arr.join('');
		var r = data.length % 3;
		return (r ? enc.slice(0, r - 3) : enc) + '==='.slice(r || 3);
	},

	// Prototyping and property modifications are used only to ensure legacy browser support for needed 
	// functionality and is otherwise avoided to limit potential conflicts during code integration or customization. 
	// One instance is currently implemented: adding response array support to net requests if not present.
	validateResponseArrayFunctionality : function () {
		if (Z.tileSource == 'ZoomifyImageFile' && !Z.responseArraySupported && !Z.responseArrayPrototyped) {
			Z.Utils.defineObjectProperty(XMLHttpRequest.prototype, 'response', {
				get : function () { return new VBArray(this.responseBody).toArray(); }
			});
			Z.responseArrayPrototyped = true;
		}
	},
	
	defineObjectProperty : function (obj, name, def) {
		if (Z.definePropertySupported) {
			Object.defineProperty(obj, name, def);			
		} else {
			// DEV NOTE: verify value of optional implementation.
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
		var IMAGE_LOAD_TIMEOUT = parseFloat(this.getResource('DEFAULT_IMAGELOADTIMEOUT'));

		var timeoutFunc = function () {
			console.log(Z.Utils.getResource('ERROR_IMAGEREQUESTTIMEDOUT'));
			complete(false);
			
			// Debug option: Append source data to error message above: + ": " + src);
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
		timeout = window.setTimeout(timeoutFunc, IMAGE_LOAD_TIMEOUT);
		image.src = src;
	},
	
	

	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
	//:::::::::::::::::::::::::::: MISCELLANEOUS UTILITY FUNCTIONS :::::::::::::::::::::::
	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::

	getCurrentUTCDateAsString : function () {
		var date = new Date();
		var month = ((date.getUTCMonth() + 1 < 10) ? '0' : '') + (date.getUTCMonth() + 1);
		var day = ((date.getUTCDate() < 10) ? '0' : '') + date.getUTCDate();
		var hour = ((date.getUTCHours() < 10) ? '0' : '') + date.getUTCHours();
		var minute = ((date.getUTCMinutes() < 10) ? '0' : '') + date.getUTCMinutes();
		var second = ((date.getUTCSeconds() < 10) ? '0' : '') + date.getUTCSeconds();
		return date.getUTCFullYear() + month + day + hour + minute + second;
	},
	
	cacheProofPath : function (url) {
		// Uses time stamp plus counter to guarantee uniqueness. Implementation with only time stamp fails to produce unique value on some versions of some browsers, and appending Math.random() slower. 
		// Apply to support setImage feature, non-caching implementations, and to avoid IE problem leading to correct image with wrong dimensions. (DEV NOTE: Formerly limited to Z.browser == Z.browsers.IE)
		// Note: currently applied to most XML calls prior to loadXML(), to image folder tile requests in function formatTilePathImageFolder.  NOT applied directly in loadXML function in Z.NetConnector because not 
		// applied to all XML paths. Not applied to annotation XML where Z.simplePath used to prevent modifications to provided path. Also not applied to JSON paths. Not applied in PFF requests due to server 
		// parsing requirements. Applied to all ZIF byterange requests directly in Z.NetConnector. Further consolidation and broader application anticipated in future releases.
		url += '?t' + new Date().getTime().toString() + 'n' + Z.cacheProofCounter.toString();
		Z.cacheProofCounter += 1;
		return url;
	},

	easing : function (b, t, c, d) {
		// Key: b=start position, t=target position, c=current time or position, d=duration or distance total, calculated s = span (~ in/out quintic)
		var s = t - b;
		if ((c /= d / 2) < 1) {
			return s / 2 * c * c * c * c * c + b;
		} else {
			return s / 2 * ((c -= 2) * c * c * c * c + 2) + b;
		}
	},
	
	functionCallWithDelay : function (functionToCall, delay) {
		var timer = window.setTimeout( functionToCall, delay);
	},
	
	nodeIsInViewer : function (nodeToTest) {
		var isInViewer = false;
		var ancestor = nodeToTest;
		while (isInViewer == false) {
			if (ancestor) {
				if (ancestor.id) {
					if (ancestor.id == 'ViewerDisplay') {
						isInViewer = true;
					} else {
						ancestor = ancestor.parentNode;
					}
				} else {
					ancestor = ancestor.parentNode;
				}
			} else {
				break;
			}
		}
		return isInViewer;
	},
	
	// Limit total digits, not just decimal places like JavaScript toFixed function, but do not convert to string.
	roundToFixed : function (value, digits) {
		var digitsBeforeDec = Math.round(value).toString().length;
		var digitsAfterDec = digits - digitsBeforeDec;
		var targetDigits = (digitsAfterDec < 0) ? 0 : digitsAfterDec;
		var roundFactor = Math.pow(10, targetDigits); 
		value = Math.round(value * roundFactor) / roundFactor;
		return value;
	},
	
	// Returns pseudo-random integer between min and max.
	getRandomInt : function (min, max) {
		return Math.floor(Math.random() * (max - min + 1)) + min;
	},
	
	getSign : function (x) {
		return x ? x < 0 ? -1 : 1 : 0;
	},
	
	

	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
	//::::::::::::::::::::::::::::: DEBUGGING UTILITY FUNCTIONS :::::::::::::::::::::::::::
	//::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
	
	configureHelpDisplay : function () {
		// Calculate help display dimensions, position, and presentation.
		var marginW = 80, marginH = 80;
		var mdW = parseInt(this.getResource('UI_HELPDISPLAYWIDTH'), 10);
		var mdH = parseInt(this.getResource('UI_HELPDISPLAYHEIGHT'), 10);
		if (mdW >= Z.viewerW) { 
			mdW = Z.viewerW - marginW; 
			marginW -= 40;
		}
		if (mdH >= Z.viewerH) { 
			mdH = Z.viewerH - marginH;
			marginH -= 40;
		}
		var mdL = Z.viewerW - mdW - marginW;
		var mdT = Z.viewerH - mdH - marginH;
		var scrnColor = this.getResource('DEFAULT_HELPSCREENCOLOR');
		var btnColor = this.getResource('DEFAULT_HELPBUTTONCOLOR');

		// Create help display.
		Z.HelpDisplay = this.createContainerElement('div', 'HelpDisplay', 'inline-block', 'absolute', 'hidden', mdW + 'px', mdH + 'px', mdL + 'px', mdT + 'px', 'solid', '1px', scrnColor, '0px', '0px', 'normal', null, true);
		Z.ViewerDisplay.appendChild(Z.HelpDisplay);
		var helpTextBox = Z.Utils.createContainerElement('div', 'helpTextBox', 'inline-block', 'absolute', null, (mdW - 50) + 'px', (mdH - 74) + 'px', '4px', '4px', 'solid', '1px', 'white', '0px', '20px', null);
		helpTextBox.style.overflowY = 'auto';
		// Alternative implementation: text rather than HTML content.
		//var helpTextBox = Z.Utils.createTextElement('helpTextBox', '', (mdW - 18) + 'px', (mdH - 40) + 'px', '4px', '4px', '4px', 'solid', '1px', true, 'verdana', '12px', 'none', null, 1, 'auto', 'auto', null);		
		Z.HelpDisplay.appendChild(helpTextBox);
		Z.help = document.getElementById('helpTextBox');

		// Ensure help display is in front of contents of viewport.
		var uiElementsBaseZIndex = parseInt(Z.Utils.getResource('DEFAULT_UIELEMENTBASEZINDEX'), 10);
		Z.HelpDisplay.style.zIndex = (uiElementsBaseZIndex + 9).toString();

		// Configure and add display buttons.
		var btnW = 56;
		var btnH = 18;
		var dvdrW = 10;
		var dvdrH = 5;
		var btnL = mdW;
		var btnT = mdH - btnH - dvdrH;
		var btnTxt;

		btnL -= (btnW + dvdrW);
		btnTxt = this.getResource('UI_HELPOKBUTTONTEXT');
		var buttonHelpOk = new Z.Utils.Button('buttonHelpOk', btnTxt, null, null, null, null, btnW + 'px', btnH + 'px', btnL + 'px', btnT + 'px', 'mousedown', this.helpOkButtonHandler, 'TIP_HELPOK', 'solid', '1px', btnColor, '0px', '0px');
		Z.HelpDisplay.appendChild(buttonHelpOk.elmt);
	},

	helpOkButtonHandler : function (event) {
		Z.Utils.hideHelp();
		return true;
	},
	
	showHelp : function (helpContent) {
		// Create help display on first use.
		if (!Z.HelpDisplay) { Z.Utils.configureHelpDisplay(); }
		if (Z.help) {
			Z.help.innerHTML = unescape(helpContent);
			Z.HelpDisplay.style.display = 'inline-block';
			
			var buttonHelpOk = document.getElementById('buttonHelpOk');
			buttonHelpOk.style.display = 'inline-block';

			// Alternative implementation: text rather than HTML content.
			//Z.help.value = helpContent; 
			//var mTB = document.getElementById('textBoxFor-helpBox');
			//if (mTB) { mTB.firstChild.style.textAlign = 'left'; }
		}		
	},

	hideHelp : function () {
		Z.HelpDisplay.style.display = 'none';
	},
	
	configureMessageDisplay : function () {
		// Calculate message display dimensions, position, and presentation.
		var mdW = parseInt(this.getResource('UI_MESSAGEDISPLAYWIDTH'), 10);
		var mdH = parseInt(this.getResource('UI_MESSAGEDISPLAYHEIGHT'), 10);
		var mdL = 40;
		var mdT = Z.viewerH - mdH - 40;
		// Alternative implementation: lower right of viewer.
		//var mdL = Z.viewerW - mdW - 80;
		//var mdT = Z.viewerH - mdH - 80;
		var scrnColor = this.getResource('DEFAULT_MESSAGESCREENCOLOR');
		var btnColor = this.getResource('DEFAULT_MESSAGEBUTTONCOLOR');

		// Create message display.
		Z.MessageDisplay = this.createContainerElement('div', 'MessageDisplay', 'inline-block', 'absolute', 'hidden', mdW + 'px', mdH + 'px', mdL + 'px', mdT + 'px', 'solid', '1px', scrnColor, '0px', '0px', 'normal', null, true);
		Z.ViewerDisplay.appendChild(Z.MessageDisplay);
		
		// Ensure message display is in front of contents of viewport.
		var uiElementsBaseZIndex = parseInt(Z.Utils.getResource('DEFAULT_UIELEMENTBASEZINDEX'), 10);
		Z.MessageDisplay.style.zIndex = (uiElementsBaseZIndex + 10).toString();

		var messageBox = Z.Utils.createTextElement('messageBox', '', (mdW - 18) + 'px', (mdH - 40) + 'px', '4px', '4px', '4px', 'solid', '1px', true, 'verdana', '12px', 'none', null, 1, 'auto', 'auto', null);
		Z.MessageDisplay.appendChild(messageBox);
		Z.messages = document.getElementById('messageBox');

		// Configure and add display buttons.
		var btnW = 56;
		var btnH = 18;
		var dvdrW = 10;
		var dvdrH = 5;
		var btnL = mdW;
		var btnT = mdH - btnH - dvdrH;
		var btnTxt;

		// DEV NOTE: Cancel option not required for current feature set.
		/* btnL -= (btnW + dvdrW);
		btnTxt = this.getResource('UI_MESSAGECANCELBUTTONTEXT');
		var buttonMessageCancel = new Z.Utils.Button('buttonMessageCancel', btnTxt, null, null, null, null, btnW + 'px', btnH + 'px', btnL + 'px', btnT + 'px', 'mousedown', this.messageCancelButtonHandler, 'TIP_MESSAGECANCEL', 'solid', '1px', btnColor, '0px', '0px');
		Z.MessageDisplay.appendChild(buttonMessageCancel.elmt);
		*/

		btnL -= (btnW + dvdrW);
		btnTxt = this.getResource('UI_MESSAGEOKBUTTONTEXT');
		var buttonMessageOk = new Z.Utils.Button('buttonMessageOk', btnTxt, null, null, null, null, btnW + 'px', btnH + 'px', btnL + 'px', btnT + 'px', 'mousedown', this.messageOkButtonHandler, 'TIP_MESSAGEOK', 'solid', '1px', btnColor, '0px', '0px');
		Z.MessageDisplay.appendChild(buttonMessageOk.elmt);
	},

	messageOkButtonHandler : function (event) {
		Z.Utils.hideMessage();
		if (Z.Viewport && Z.coordinatesVisible) { Z.Viewport.setCoordinatesDisplayVisibility(false); }
		return true;
	},

	messageCancelButtonHandler : function (event) {
		// DEV NOTE: Cancel option not required by current feature set.
		Z.Utils.hideMessage();
		return false;
	},

	showMessage : function (messageText, button, displayTime, textAlign, once) {
		// Create message display on first use and clear any pending message timers prior to new use.
		if (!Z.MessageDisplay) { Z.Utils.configureMessageDisplay(); }
		if (Z.MessageDisplay.messageTimer) { window.clearTimeout(MessageDisplay.messageTimer); }
			
		// Record and check prior displays if message to be displayed only once.
		var displayOK = true;
		if (once) {
			if (Z.Utils.arrayIndexOf(Z.messageDisplayList, messageText) != -1) {
				displayOK = false;
			} else {
				Z.messageDisplayList[Z.messageDisplayList.length] = messageText;
			}
		}
		if (displayOK) {
			// Show message display.
			if (Z.messages) { Z.messages.value = messageText; }
			Z.MessageDisplay.style.display = 'inline-block';
			if (typeof textAlign !== 'undefined' && textAlign !== null) {
				var mTB = document.getElementById('textBoxFor-messageBox');
				if (mTB) { mTB.firstChild.style.textAlign = textAlign; }
			}

			// Add buttons if specified.
			var buttonMessageOk = document.getElementById('buttonMessageOk');
			var mdH = parseInt(this.getResource('UI_MESSAGEDISPLAYHEIGHT'), 10);
			if (typeof button !== 'undefined' && button !== null && button) {
				buttonMessageOk.style.display = 'inline-block';
				Z.MessageDisplay.style.height = mdH + 'px';
			} else {
				buttonMessageOk.style.display = 'none';
				Z.MessageDisplay.style.height = (mdH - 22) + 'px';
			}

			// Automatically hide message if display time specified.			
			if (typeof displayTime !== 'undefined' && displayTime !== null && !isNaN(displayTime)) { 
				if (typeof Z.MessageDisplay.messageTimer !== 'undefined' && Z.MessageDisplay.messageTimer !== null) { window.clearTimeout(Z.MessageDisplay.messageTimer); }
				if (typeof displayTime === 'undefined' || displayTime === null) { displayTime = 3000; }
				Z.MessageDisplay.messageTimer = window.setTimeout(Z.Utils.hideMessageTimerHandler, displayTime);
			}
		}
	},

	getMessage : function () {
		var messageText = '';
		if (Z.messages && Z.Utils.stringValidate(Z.messages.value)) {
			messageText = Z.messages.value;
		}
		return messageText;
	},

	hideMessage : function () {
		if (Z.MessageDisplay) {
			Z.MessageDisplay.style.display = 'none';
		}
	},

	hideMessageTimerHandler : function () {
		if (Z.MessageDisplay.messageTimer) {
			window.clearTimeout(Z.MessageDisplay.messageTimer);
			Z.MessageDisplay.messageTimer = null;
		}
		Z.Utils.hideMessage();
	}
};