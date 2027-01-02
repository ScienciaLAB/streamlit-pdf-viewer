<template>
  <div :style="pdfContainerStyle" ref="pdfContainer" id="pdfContainer" class="container-wrapper">
    <div class="scrolling-container">
      <div id="pdfViewer"></div>
    </div>
    <div class="zoom-controls">
      <button class="zoom-button" @click.stop="toggleZoomPanel">
        {{ Math.round(currentZoom * 100) }}%
      </button>
      <div v-if="showZoomPanel" class="zoom-panel">
        <div class="zoom-input-container">
          <input
              type="number"
              class="zoom-input"
              v-model="manualZoomInput"
              @keyup.enter="applyManualZoom"
              @blur="applyManualZoom"
          />
          <span class="zoom-input-percent">%</span>
        </div>
        <div class="zoom-separator"></div>
        <button class="zoom-option" @click="zoomIn">
          <span class="zoom-icon">+</span> Zoom In
        </button>
        <button class="zoom-option" @click="zoomOut">
          <span class="zoom-icon">−</span> Zoom Out
        </button>
        <div class="zoom-separator"></div>
        <button class="zoom-option" @click="fitToWidth">
          <span class="zoom-icon">↔</span> Fit to Width
        </button>
        <button class="zoom-option" @click="fitToHeight">
          <span class="zoom-icon">↕</span> Fit to Height
        </button>
        <button
            v-for="preset in zoomPresets"
            :key="preset"
            class="zoom-option zoom-preset"
            :class="{ active: Math.abs(currentZoom - preset) < 0.01 }"
            @click="setZoom(preset)"
        >
          {{ Math.round(preset * 100) }}%
        </button>
      </div>
    </div>
  </div>
</template>

<script>
import {onMounted, computed, ref, onUnmounted, watch} from "vue";
import "pdfjs-dist/web/pdf_viewer.css";
import "pdfjs-dist/build/pdf.worker.mjs";
import {getDocument} from "pdfjs-dist/build/pdf";
import {Streamlit} from "streamlit-component-lib";
import * as pdfjsLib from "pdfjs-dist";
import {debounce} from 'lodash';

const CMAP_URL = "pdfjs-dist/cmaps/";
const CMAP_PACKED = true;
const ENABLE_XFA = true;
const acceptedBorderStyleAttributes = ['solid', 'dashed', 'dotted', 'double', 'groove', 'ridge', 'inset', 'outset', 'none', undefined, null];

export default {
  props: ["args"],

  setup(props) {
    const totalHeight = ref(0);
    const maxWidth = ref(0);
    const pageScales = ref([]);
    const pageHeights = ref([]);
    const loadedPages = ref([]);
    const currentFrameHeight = ref(props.args.height || 0);
    const showZoomPanel = ref(false);

    const initialZoom = props.args.zoom_level === null || props.args.zoom_level === undefined ? 'auto' : props.args.zoom_level;
    const localZoomLevel = ref(initialZoom);
    const currentZoom = ref(1); // Will be updated on render

    const zoomPresets = [0.5, 0.75, 1, 1.25, 1.5, 2];
    const pdfInstance = ref(null);
    const pdfContainer = ref(null);
    const manualZoomInput = ref(100);
    const isRendering = ref(false);
    // Set when a render is requested while another one is in progress, so the latest args are not dropped.
    let renderPending = false;

    // Read from props at use time: args can change between Streamlit reruns without remounting the component.
    const renderText = () => props.args.render_text === true;
    const allowClickableAnnotationsWithTextRendering = () => props.args.allow_clickable_annotations_with_text_rendering === true;
    const persistentHighlight = () => renderText() && props.args.persistent_highlight === true;
    const persistentHighlightColor = () => props.args.persistent_highlight_color || 'rgba(255, 235, 59, 0.4)';

    // Highlights made by the user, in page coordinates at scale 1 (like the annotations), so that they can be
    // drawn again at any zoom level after the pages are re-rendered.
    let storedHighlights = [];

    const drawHighlight = (highlight, pageDiv) => {
      const scale = Number(pageDiv.dataset.scale);
      const mark = document.createElement('div');
      mark.className = 'persistent-highlight';
      mark.style.position = 'absolute';
      mark.style.left = `${highlight.x * scale}px`;
      mark.style.top = `${highlight.y * scale}px`;
      mark.style.width = `${highlight.width * scale}px`;
      mark.style.height = `${highlight.height * scale}px`;
      mark.style.background = highlight.color;
      mark.style.pointerEvents = 'none';
      mark.style.mixBlendMode = 'multiply';
      mark.style.zIndex = '9';
      pageDiv.appendChild(mark);
    };

    const drawStoredHighlights = (pageDiv) => {
      if (!persistentHighlight()) return;
      storedHighlights
          .filter((highlight) => highlight.page === Number(pageDiv.dataset.pageNumber))
          .forEach((highlight) => drawHighlight(highlight, pageDiv));
    };

    const removeDrawnHighlights = () => {
      document.querySelectorAll('#pdfViewer .persistent-highlight').forEach((el) => el.remove());
    };

    // Converts the current text selection into highlights, so it survives after the browser clears the native selection.
    const persistSelection = () => {
      if (!persistentHighlight()) return;
      const selection = window.getSelection();
      if (!selection || selection.isCollapsed || selection.rangeCount === 0) return;
      const pages = Array.from(document.querySelectorAll('#pdfViewer .page'));
      for (let i = 0; i < selection.rangeCount; i++) {
        Array.from(selection.getRangeAt(i).getClientRects()).forEach((rect) => {
          if (rect.width < 1 || rect.height < 1) return;
          const cx = rect.left + rect.width / 2;
          const cy = rect.top + rect.height / 2;
          const pageDiv = pages.find((div) => {
            const pageRect = div.getBoundingClientRect();
            return cx >= pageRect.left && cx <= pageRect.right && cy >= pageRect.top && cy <= pageRect.bottom;
          });
          if (!pageDiv) return;
          const pageRect = pageDiv.getBoundingClientRect();
          const scale = Number(pageDiv.dataset.scale);
          const highlight = {
            page: Number(pageDiv.dataset.pageNumber),
            x: (rect.left - pageRect.left) / scale,
            y: (rect.top - pageRect.top) / scale,
            width: rect.width / scale,
            height: rect.height / scale,
            color: persistentHighlightColor(),
          };
          storedHighlights.push(highlight);
          drawHighlight(highlight, pageDiv);
        });
      }
      selection.removeAllRanges();
    };

    const clearPersistentHighlights = () => {
      storedHighlights = [];
      removeDrawnHighlights();
    };

    const handleHighlightKeydown = (event) => {
      if (event.key === 'Escape') clearPersistentHighlights();
    };

    const parseWidthValue = (widthValue, fallbackValue = window.innerWidth) => {
      if (typeof widthValue === "string" && widthValue.endsWith("%")) {
        const num = parseFloat(widthValue)
        if (!isNaN(num)) {
          return {type: "percent", value: num / 100}
        }
      }
      const numeric = Number(widthValue)
      if (!isNaN(numeric) && numeric > 0) {
        return {type: "pixel", value: numeric}
      }
      return {type: "pixel", value: fallbackValue}
    }

    const pdfContainerStyle = computed(() => {
      const result = parseWidthValue(props.args.width, window.innerWidth);
      const widthCSS = result.type === "percent" ? `${result.value * 100}%` : `${result.value}px`;
      const style = {
        width: widthCSS,
        height: props.args.height ? `${props.args.height}px` : 'auto',
        position: 'relative',
      };

      const align = props.args.viewer_align || 'center';
      if (align === 'center') {
        style.marginLeft = 'auto';
        style.marginRight = 'auto';
      } else if (align === 'left') {
        style.marginLeft = '0';
        style.marginRight = 'auto';
      } else if (align === 'right') {
        style.marginLeft = 'auto';
        style.marginRight = '0';
      }

      return style;
    });

    const clearExistingCanvases = (pdfViewer) => {
      if (!pdfViewer) return;
      pdfViewer.innerHTML = '';
    };

    const createCanvasForPage = (page, scale, rotation, pageNumber, resolutionRatioBoost = 1) => {
      const viewport = page.getViewport({scale, rotation});
      const ratio = (window.devicePixelRatio || 1) * resolutionRatioBoost;

      const canvas = document.createElement("canvas");
      canvas.id = `canvas_page_${pageNumber}`;
      canvas.height = viewport.height * ratio;
      canvas.width = viewport.width * ratio;
      canvas.style.width = `${viewport.width}px`;
      canvas.style.height = `${viewport.height}px`;
      canvas.style.display = "block";
      canvas.getContext("2d").scale(ratio, ratio);

      return canvas;
    };

    const renderAnnotation = (annotation, annotationIndex, pageDiv, scale) => {
      const annotationDiv = document.createElement('div');
      annotation.id = `${annotation.id || annotationIndex}`
      annotationDiv.id = `annotation-${annotation.id}`;
      annotationDiv.setAttribute("data-index", annotation.id);
      // 0-based positional index, independent of user-supplied annotation.id. Used by scroll_to_annotation.
      annotationDiv.setAttribute("data-position", annotationIndex);
      annotationDiv.style.position = 'absolute';
      annotationDiv.style.left = `${annotation.x * scale}px`;
      annotationDiv.style.top = `${annotation.y * scale}px`;
      annotationDiv.style.width = `${annotation.width * scale}px`;
      annotationDiv.style.height = `${annotation.height * scale}px`;
      let border = annotation.border
      if (!annotation.border || !acceptedBorderStyleAttributes.includes(annotation.border)) {
        border = "solid"
      }
      annotationDiv.style.outline = `${props.args.annotation_outline_size * scale}px ${border} ${annotation.color}`;
      const annotationsClickable = !renderText() || allowClickableAnnotationsWithTextRendering();
      annotationDiv.style.cursor = annotationsClickable ? 'pointer' : 'text';
      annotationDiv.style.pointerEvents = annotationsClickable ? 'auto' : 'none';
      // Use higher z-index when annotations need to be above text layer (z-index 11)
      annotationDiv.style.zIndex = (renderText() && allowClickableAnnotationsWithTextRendering()) ? 12 : 10;

      if (annotationsClickable) {
        annotationDiv.addEventListener('click', () => {
          Streamlit.setComponentValue({
            clicked_annotation: {index: annotation.id, ...annotation},
            // Unique per click, so the Python side can run on_annotation_click once per click, not on every rerun.
            click_id: `${Date.now()}-${Math.random().toString(36).slice(2)}`,
          });
        });
      }

      pageDiv.appendChild(annotationDiv);
    };

    const renderPage = async (page, canvas, viewport, annotations, annotationCount) => {
      const renderContext = {
        canvasContext: canvas.getContext("2d"),
        viewport: viewport
      };

      await page.render(renderContext).promise;

      const pageDiv = document.createElement('div');
      pageDiv.className = 'page';
      pageDiv.dataset.pageNumber = page.pageNumber;
      pageDiv.dataset.scale = viewport.scale;
      pageDiv.style.position = 'relative';
      pageDiv.style.width = `${viewport.width}px`;
      pageDiv.style.height = `${viewport.height}px`;
      pageDiv.style.marginBottom = `${props.args.pages_vertical_spacing}px`;

      if (props.args.show_page_separator) {
        pageDiv.style.borderBottom = '1px solid #ddd';
      }

      const canvasWrapper = document.createElement('div');
      canvasWrapper.className = 'canvasWrapper';
      canvasWrapper.style.position = 'absolute';
      canvasWrapper.style.top = '0';
      canvasWrapper.style.left = '0';
      canvasWrapper.appendChild(canvas);

      pageDiv.appendChild(canvasWrapper);

      if (renderText()) {
        const textContent = await page.getTextContent();
        const textLayerDiv = document.createElement("div");
        textLayerDiv.className = "textLayer";
        textLayerDiv.style.zIndex = "11";
        textLayerDiv.style.position = 'absolute';
        textLayerDiv.style.top = '0';
        textLayerDiv.style.left = '0';
        textLayerDiv.style.height = `${viewport.height}px`;
        textLayerDiv.style.width = `${viewport.width}px`;

        const textLayer = new pdfjsLib.TextLayer({
          textContentSource: textContent,
          container: textLayerDiv,
          viewport: viewport,
          textDivs: []
        });
        await textLayer.render();

        pageDiv.appendChild(textLayerDiv);
      }

      if (annotations && annotations.length > 0) {
        annotations.forEach((annotation, index) => {
          const annotationUniqueIndex = annotationCount + index
          renderAnnotation(annotation, annotationUniqueIndex, pageDiv, viewport.scale);
        });
      }

      drawStoredHighlights(pageDiv);

      const pdfViewer = document.getElementById("pdfViewer");
      pdfViewer.appendChild(pageDiv);
    };

    const getPagesToRender = (numPages) => {
      if (props.args.pages_to_render.length === 0) {
        return Array.from({length: numPages}, (_, i) => i + 1);
      }
      return props.args.pages_to_render;
    };

    const renderPdfPages = async (pdf, pdfViewer, pagesToRender) => {
      totalHeight.value = 0;
      pageScales.value = [];
      pageHeights.value = [];
      loadedPages.value = [];

      const resolutionBoost = props.args.resolution_boost || 1;
      let maxPageWidth = 0;

      // Determine the final scale for all pages
      const firstPage = await pdf.getPage(1);
      const unscaledViewport = firstPage.getViewport({scale: 1.0});
      let finalScale;
      if (localZoomLevel.value === 'auto') {
        finalScale = (maxWidth.value / unscaledViewport.width) * 0.98; // Fit to width
      } else if (localZoomLevel.value === 'auto-height') {
        const containerHeight = pdfContainer.value.clientHeight;
        // If no height is specified or container height is too small, fall back to fit-to-width
        if (!props.args.height || containerHeight < 50) {
          finalScale = (maxWidth.value / unscaledViewport.width) * 0.98; // Fit to width
        } else {
          finalScale = (containerHeight / unscaledViewport.height) * 0.98; // Fit to height
        }
      } else {
        finalScale = localZoomLevel.value; // Use numeric zoom
      }
      currentZoom.value = finalScale;
      manualZoomInput.value = Math.round(finalScale * 100);

      let annotationCount = 0;

      for (let pageNumber = 1; pageNumber <= pdf.numPages; pageNumber++) {
        const page = await pdf.getPage(pageNumber);
        const rotation = page.rotate;

        pageScales.value.push(finalScale);
        pageHeights.value.push(page.getViewport({scale: 1.0, rotation}).height);

        const scaledViewport = page.getViewport({scale: finalScale, rotation});
        if (scaledViewport.width > maxPageWidth) {
          maxPageWidth = scaledViewport.width;
        }

        if (pagesToRender.includes(pageNumber)) {
          const canvas = createCanvasForPage(page, finalScale, rotation, pageNumber, resolutionBoost);
          pdfViewer.style.setProperty('--scale-factor', finalScale);

          const annotationsForPage = props.args.annotations.filter(
              anno => Number(anno.page) === pageNumber
          );

          // Each page div is the viewport height, plus its bottom margin and the optional 1px separator.
          totalHeight.value += scaledViewport.height + props.args.pages_vertical_spacing
              + (props.args.show_page_separator ? 1 : 0);
          await renderPage(page, canvas, scaledViewport, annotationsForPage, annotationCount);
          annotationCount += annotationsForPage.length

          if (canvas.id) {
            loadedPages.value.push(canvas.id);
          }
        }
      }

      if (pagesToRender.length > 0) {
        totalHeight.value -= props.args.pages_vertical_spacing;
      }

      pdfViewer.style.width = `${maxPageWidth}px`;
      pdfViewer.style.marginLeft = 'auto';
      pdfViewer.style.marginRight = 'auto';
    };

    const alertError = (error) => {
      console.error(error);
      window.alert(error.message);
    };

    const loadPdfs = async (url) => {
      pdfjsLib.GlobalWorkerOptions.workerSrc = 'pdfjs-dist/build/pdf.worker.mjs';
      try {
        const loadingTask = getDocument({
          url: url,
          cMapUrl: CMAP_URL,
          cMapPacked: CMAP_PACKED,
          enableXfa: ENABLE_XFA,
          // Defense in depth against malicious fonts (see CVE-2024-4367): never compile font code with eval.
          isEvalSupported: false,
        });
        const pdf = await loadingTask.promise;
        pdfInstance.value = pdf;

        const pdfViewer = document.getElementById("pdfViewer");
        clearExistingCanvases(pdfViewer);

        const pagesToRender = getPagesToRender(pdf.numPages);
        await renderPdfPages(pdf, pdfViewer, pagesToRender);
        scrollToItem();
      } catch (error) {
        alertError(error);
      }
    };

    const scrollToItem = () => {
      const behavior = props.args.scroll_behavior || "smooth";
      if (props.args.scroll_to_page) {
        const page = document.getElementById(`canvas_page_${props.args.scroll_to_page}`);
        if (page) {
          page.scrollIntoView({behavior});
        }
      } else if (props.args.scroll_to_annotation) {
        // Public API is 1-based; data-position is 0-based.
        const annotation = document.querySelector(`[id^="annotation-"][data-position="${props.args.scroll_to_annotation - 1}"]`);
        if (annotation) {
          annotation.scrollIntoView({behavior, block: "center"});
        }
      }
    };

    const setFrameHeight = () => {
      const newHeight = props.args.height ? props.args.height : totalHeight.value;
      if (newHeight !== currentFrameHeight.value) {
        Streamlit.setFrameHeight(newHeight);
        currentFrameHeight.value = newHeight;
      }
    };

    const setFrameWidth = () => {
      const result = parseWidthValue(props.args.width, window.innerWidth);
      let newMaxWidth;
      if (result.type === "percent") {
        newMaxWidth = Math.min(Math.floor(result.value * window.innerWidth), window.innerWidth);
      } else {
        newMaxWidth = result.value;
      }

      if (newMaxWidth !== maxWidth.value) {
        maxWidth.value = newMaxWidth;
      }
    };

    const handleResize = async () => {
      if (isRendering.value) {
        renderPending = true;
        return;
      }
      // Skip render if container is hidden (e.g., inactive Streamlit tab)
      if (pdfContainer.value && pdfContainer.value.clientWidth === 0) return;
      isRendering.value = true;
      try {
        const binaryDataUrl = `data:application/pdf;base64,${props.args.binary}`;
        setFrameWidth();
        await loadPdfs(binaryDataUrl);
        setFrameHeight();

      } catch (error) {
        console.error(error);
      } finally {
        isRendering.value = false;
      }
      if (renderPending) {
        renderPending = false;
        handleResize();
      }
    };

    watch(() => props.args.binary, () => {
      // The highlights belong to the previous document.
      clearPersistentHighlights();
      handleResize();
    });

    // Streamlit sends a fresh args object on every rerun, so compare by value to re-render only on real changes.
    watch(() => JSON.stringify([
      props.args.annotations,
      props.args.pages_to_render,
      props.args.render_text,
      props.args.resolution_boost,
      props.args.pages_vertical_spacing,
      props.args.annotation_outline_size,
      props.args.show_page_separator,
      props.args.allow_clickable_annotations_with_text_rendering,
      props.args.width,
      props.args.height,
    ]), () => {
      handleResize();
    });

    // Turning the option off hides the highlights, turning it on again shows them. No re-render needed.
    watch(persistentHighlight, () => {
      removeDrawnHighlights();
      document.querySelectorAll('#pdfViewer .page').forEach(drawStoredHighlights);
    });

    // A new scroll target only needs a scroll, not a re-render. A re-render in progress scrolls when it finishes.
    watch(() => JSON.stringify([props.args.scroll_to_page, props.args.scroll_to_annotation]), () => {
      if (!isRendering.value) {
        scrollToItem();
      }
    });

    watch(() => props.args.zoom_level, (newVal) => {
      localZoomLevel.value = newVal === null || newVal === undefined ? 'auto' : newVal;
      handleResize();
    });

    watch(() => props.args.viewer_align, () => {
      handleResize();
    });

    const setZoom = (zoomLevel) => {
      localZoomLevel.value = zoomLevel;
      showZoomPanel.value = false;
      handleResize();
    };

    const zoomIn = () => {
      const newZoom = Math.min(currentZoom.value * 1.2, 10);
      setZoom(newZoom);
    };

    const zoomOut = () => {
      const newZoom = Math.max(currentZoom.value / 1.2, 0.1);
      setZoom(newZoom);
    };

    const fitToWidth = () => {
      setZoom('auto');
    };

    const fitToHeight = async () => {
      // If no height is specified, fall back to fit-to-width
      if (!props.args.height) {
        setZoom('auto');
      } else {
        setZoom('auto-height');
      }
    };

    const toggleZoomPanel = () => {
      showZoomPanel.value = !showZoomPanel.value;
      if (showZoomPanel.value) {
        manualZoomInput.value = Math.round(currentZoom.value * 100);
      }
    };

    const applyManualZoom = () => {
      let zoomValue = parseFloat(manualZoomInput.value);
      if (!isNaN(zoomValue) && zoomValue > 0) {
        // Clamp the zoom value between 10% and 1000%
        zoomValue = Math.max(10, Math.min(zoomValue, 1000));
        setZoom(zoomValue / 100);
      } else {
        // Reset input if invalid
        manualZoomInput.value = Math.round(currentZoom.value * 100);
      }
    };

    const handleClickOutside = (event) => {
      if (showZoomPanel.value && !event.target.closest('.zoom-controls')) {
        showZoomPanel.value = false;
      }
    };

    const debouncedHandleResize = debounce(handleResize, 200);

    let lastContainerWidth = 0;
    const resizeObserver = new ResizeObserver((entries) => {
      const entry = entries[0];
      const newWidth = entry.contentRect.width;
      if (lastContainerWidth === 0 && newWidth > 0) {
        debouncedHandleResize();
      }
      lastContainerWidth = newWidth;
    });

    onMounted(() => {
      debouncedHandleResize();
      window.addEventListener("resize", debouncedHandleResize);
      document.addEventListener('click', handleClickOutside);
      document.addEventListener('mouseup', persistSelection);
      document.addEventListener('keydown', handleHighlightKeydown);
      if (pdfContainer.value) {
        resizeObserver.observe(pdfContainer.value);
      }
    });

    onUnmounted(() => {
      window.removeEventListener("resize", debouncedHandleResize);
      document.removeEventListener('click', handleClickOutside);
      document.removeEventListener('mouseup', persistSelection);
      document.removeEventListener('keydown', handleHighlightKeydown);
      resizeObserver.disconnect();
    });

    return {
      pdfContainer,
      pdfContainerStyle,
      showZoomPanel,
      currentZoom,
      localZoomLevel,
      zoomPresets,
      manualZoomInput,
      setZoom,
      zoomIn,
      zoomOut,
      fitToWidth,
      fitToHeight,
      toggleZoomPanel,
      applyManualZoom,
    };
  },
};
</script>

<style scoped>
.container-wrapper {
  position: relative;
}

.scrolling-container {
  height: 100%;
  overflow: auto;
}

.zoom-controls {
  position: absolute;
  top: 20px;
  right: 20px;
  z-index: 100;
  display: flex;
  flex-direction: column;
  align-items: flex-end;
}

.zoom-button {
  background: rgba(40, 40, 40, 0.9);
  border: 1px solid rgba(255, 255, 255, 0.2);
  color: white;
  padding: 8px 16px;
  font-size: 14px;
  cursor: pointer;
  border-radius: 8px;
  box-shadow: 0 2px 10px rgba(0, 0, 0, 0.3);
  font-weight: 500;
  transition: background 0.2s;
  margin-bottom: 8px;
}

.zoom-button:hover {
  background: rgba(50, 50, 50, 0.9);
}

.zoom-panel {
  background: rgba(25, 25, 25, 0.95);
  backdrop-filter: blur(5px);
  border-radius: 8px;
  padding: 8px;
  width: 200px;
  box-shadow: 0 4px 20px rgba(0, 0, 0, 0.3);
}

.zoom-input-container {
  display: flex;
  align-items: center;
  padding: 4px 8px;
}

.zoom-input {
  width: 100%;
  background: rgba(255, 255, 255, 0.1);
  border: 1px solid rgba(255, 255, 255, 0.2);
  color: white;
  padding: 6px;
  font-size: 14px;
  border-radius: 4px;
  text-align: right;
  -moz-appearance: textfield;
}

.zoom-input::-webkit-outer-spin-button,
.zoom-input::-webkit-inner-spin-button {
  -webkit-appearance: none;
  margin: 0;
}

.zoom-input-percent {
  color: white;
  margin-left: 8px;
}

.zoom-option {
  display: flex;
  align-items: center;
  width: 100%;
  background: transparent;
  border: none;
  color: white;
  padding: 8px 12px;
  font-size: 14px;
  cursor: pointer;
  text-align: left;
  border-radius: 4px;
  transition: background 0.2s;
}

.zoom-option:hover {
  background: rgba(255, 255, 255, 0.1);
}

.zoom-option.active {
  background: rgba(255, 255, 255, 0.2);
}

.zoom-preset {
  justify-content: center;
}

.zoom-icon {
  display: inline-block;
  width: 24px;
  margin-right: 8px;
  font-weight: bold;
  text-align: center;
}

.zoom-separator {
  height: 1px;
  background: rgba(255, 255, 255, 0.2);
  margin: 8px 0;
}
</style>
