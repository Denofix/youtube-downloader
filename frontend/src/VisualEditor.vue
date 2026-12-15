<script setup lang="ts">
import { computed } from "vue";
import { active, assetUrl, bytes, type Asset, type Task } from "./api";
import { seconds } from "./clip";
import { count, errorMessage, locale, t, text } from "./i18n";
import Icon from "./Icon.vue";
import { imageDimensions, imageOptions, type VisualSettings } from "./visual";

const form = defineModel<VisualSettings>({ required: true });
const props = defineProps<{
  asset: Asset;
  output: string;
  tasks: Task[];
  busy: boolean;
  submit: (
    options: Record<string, unknown>,
    inline: boolean,
  ) => Promise<Task | undefined>;
}>();
defineEmits<{ tasks: [] }>();

const media = computed(() => props.asset.metadata);
const dimensions = computed(() =>
  imageDimensions(
    media.value.display_width || media.value.width || 1,
    media.value.display_height || media.value.height || 1,
    form.value.resize,
    props.output,
  ),
);
function editEdge(edge: "width" | "height", event: Event) {
  const input = event.target as HTMLInputElement;
  form.value.resize = { edge, pixels: input.value ? input.valueAsNumber : "" };
}

const timed = computed(
  () => props.output === "gif" || props.output === "frame",
);
const moment = computed(() =>
  seconds(
    props.output === "frame" ? form.value.frameTime : form.value.start,
    0,
  ),
);
const length = computed(() => seconds(form.value.duration, NaN));
const formatted = (n: number) =>
  n.toLocaleString(locale.value, { maximumFractionDigits: 6 });
const timeHint = computed(() =>
  media.value.duration
    ? t("Choose a time from 0 up to, but excluding, {end} s.", {
        end: formatted(media.value.duration),
      })
    : props.output === "gif"
      ? t("Start at 0 when the duration is unknown.")
      : t("Only the first frame is available when the duration is unknown."),
);
const limits =
  "Use 0.1–15 s, 1–24 frames per second and a width of 64–720 pixels.";
const issue = computed(() => {
  if (!timed.value)
    return dimensions.value.valid
      ? ""
      : t(
          "Use whole pixels and keep the image within 24 MP and the format limits.",
        );
  const start = moment.value;
  const end = media.value.duration;
  if (!(start === 0 || (start > 0 && start < Math.min(end || 0, 7200))))
    return timeHint.value;
  if (props.output === "frame") return "";
  const { fps, width } = form.value;
  if (!(
    length.value >= 0.1 &&
    length.value <= 15 &&
    Number.isInteger(fps) &&
    fps >= 1 &&
    fps <= 24 &&
    Number.isInteger(width) &&
    width >= 64 &&
    width <= 720
  ))
    return t(limits);
  const span = end ? Math.min(length.value, end - start) : length.value;
  if (Number((span * fps).toFixed(9)) <= 1)
    return t("Choose a longer interval or increase the frame rate for a GIF.");
  return "";
});
const options = computed(() => {
  if (props.output === "frame") return { frame_time: moment.value };
  if (props.output === "gif")
    return {
      start: moment.value,
      duration: length.value,
      fps: form.value.fps,
      width: form.value.width,
    };
  return imageOptions(form.value, props.output, media.value.transparent);
});

// A preview is a regular conversion. Only show a result for the same source and settings.
const key = computed(() =>
  JSON.stringify([props.asset.id, props.output, options.value]),
);
const preview = computed(() => {
  const saved = form.value.preview;
  if (!saved || saved.key !== key.value) return;
  return props.tasks.find((task) => task.id === saved.task.id) ?? saved.task;
});
const result = computed(() =>
  preview.value?.expired ? null : preview.value?.result,
);
const visual = computed(() => result.value?.visual);
async function run(inline: boolean) {
  if (issue.value || props.busy) return;
  const target = form.value;
  const snapshot = key.value;
  const task = await props.submit(options.value, inline);
  if (inline && task) target.preview = { key: snapshot, task };
}
</script>
<template>
  <div class="visual-editor">
    <template v-if="output === 'gif'">
      <div class="gif-options">
        <label
          >{{ t("Start (seconds)")
          }}<input inputmode="decimal" v-model="form.start"
        /></label>
        <label
          >{{ t("Duration (seconds)")
          }}<input inputmode="decimal" v-model="form.duration"
        /></label>
        <label
          >{{ t("Frames per second")
          }}<input type="number" min="1" max="24" v-model.number="form.fps"
        /></label>
        <label
          >{{ t("Width (pixels)")
          }}<input type="number" min="64" max="720" v-model.number="form.width"
        /></label>
      </div>
      <p v-if="!issue" class="help">
        {{ t(limits) }}
        {{ t("The GIF stops at the end of the source and never enlarges it.") }}
      </p>
    </template>
    <template v-else-if="output === 'frame'">
      <label
        >{{ t("Frame time (seconds)")
        }}<input
          inputmode="decimal"
          v-model="form.frameTime"
          :aria-invalid="!!issue"
      /></label>
      <p class="help" v-if="!issue">{{ timeHint }}</p>
    </template>
    <template v-else>
      <div class="image-tools">
        <div class="canvas">
          <img
            :alt="t('Source image')"
            :src="assetUrl(asset.id, 'preview')"
            :style="{
              background: output === 'jpg' ? form.background : undefined,
            }"
          />
        </div>
        <div>
          <div class="proportions">
            <span
              ><Icon name="link" :size="14" />{{ t("Keep proportions") }}</span
            >
            <button
              class="text-button"
              :disabled="!form.resize"
              @click="form.resize = null"
            >
              {{ t("Original size") }}
            </button>
          </div>
          <div class="edges">
            <label
              >{{ t("Width (pixels)")
              }}<input
                type="number"
                min="1"
                :value="dimensions.width"
                :aria-invalid="!dimensions.valid"
                @input="editEdge('width', $event)"
            /></label>
            <label
              >{{ t("Height (pixels)")
              }}<input
                type="number"
                min="1"
                :value="dimensions.height"
                :aria-invalid="!dimensions.valid"
                @input="editEdge('height', $event)"
            /></label>
          </div>
          <label v-if="output === 'jpg' || output === 'webp'">
            <span
              >{{ t("Image quality") }} <b>{{ form[output] }}</b></span
            >
            <input
              type="range"
              min="1"
              max="100"
              v-model.number="form[output]"
              :aria-label="t('Image quality')"
            />
          </label>
          <label class="matte" v-if="output === 'jpg' && media.transparent">
            {{ t("JPEG background") }}
            <input
              type="color"
              v-model="form.background"
              :aria-label="t('JPEG background')"
            />
            <code>{{ form.background }}</code>
          </label>
        </div>
      </div>
      <p class="help" v-if="media.transparent">
        {{
          t(
            "PNG and WebP preserve transparency. JPEG fills transparent areas with the selected colour.",
          )
        }}
      </p>
    </template>
    <p v-if="issue" class="task-error" role="alert">{{ issue }}</p>
    <div aria-live="polite">
      <div v-if="preview" class="preview-result">
        <p v-if="preview.error" class="task-error">
          {{ errorMessage(preview.error.message, preview.error.code) }}
        </p>
        <p v-else-if="preview.expired" class="task-error">
          {{ t("Result expired. Run this task again to create a new result.") }}
        </p>
        <template v-else-if="result?.asset_id">
          <img
            :key="result.asset_id"
            :alt="t(output === 'gif' ? 'GIF preview' : 'Frame preview')"
            :src="assetUrl(result.asset_id, 'preview')"
          />
          <span v-if="visual">
            {{ visual.width }} × {{ visual.height }} ·
            {{ bytes(result.result_bytes ?? null) }}
            <template v-if="visual.duration">
              · {{ count("frame", visual.frames) }} ·
              {{
                t("{duration} s", { duration: formatted(visual.duration) })
              }}</template
            >
          </span>
          <a class="primary" :href="assetUrl(result.asset_id)" download
            ><Icon name="download" :size="16" />{{ t("Download result") }}</a
          >
        </template>
        <span v-else
          ><span class="spinner" v-if="active(preview)" />
          {{ text(preview.state) }}</span
        >
        <button class="text-button" @click="$emit('tasks')">
          {{ t("Open Tasks") }}
        </button>
      </div>
    </div>
    <template v-if="!preview || (!active(preview) && !result?.asset_id)">
      <div class="actions">
        <button
          v-if="timed"
          class="secondary"
          :disabled="busy || !!issue"
          @click="run(true)"
        >
          {{ t(output === "gif" ? "Preview GIF" : "Preview frame") }}
        </button>
        <button class="primary" :disabled="busy || !!issue" @click="run(false)">
          <Icon name="convert" :size="18" />{{ t("Add conversion to queue") }}
        </button>
      </div>
      <p class="help" v-if="timed">
        {{ t("Preview saves the result in Tasks. You can download it here.") }}
      </p>
    </template>
  </div>
</template>
<style scoped>
.visual-editor {
  margin-top: 20px;
}
.gif-options {
  margin-bottom: 8px;
  align-items: end;
}
.actions,
.proportions,
.proportions span,
.matte {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.actions {
  margin-top: 20px;
}
.actions button {
  flex: 1 1 auto;
  white-space: normal;
}
.image-tools {
  display: grid;
  grid-template-columns: minmax(0, 2fr) minmax(0, 3fr);
  gap: 20px;
}
.canvas,
.preview-result {
  display: grid;
  place-items: center;
  background: var(--bg);
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 12px;
}
.canvas img,
.preview-result img {
  max-width: 100%;
  max-height: 240px;
  background: repeating-conic-gradient(#28313e 0 25%, #141923 0 50%) 0 0/16px
    16px;
}
.preview-result {
  gap: 12px;
  margin-top: 16px;
  color: var(--muted);
  font-size: 12px;
  text-align: center;
}
.preview-result img {
  max-height: 360px;
}
.preview-result a {
  text-decoration: none;
}
.proportions {
  justify-content: space-between;
  font-size: 12px;
  color: var(--muted);
}
.edges {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  align-items: end;
  gap: 12px;
  margin: 14px 0;
}
.matte {
  flex-direction: row;
  font-size: 12px;
  margin-top: 10px;
}
b {
  color: var(--text);
  float: right;
}
input[type="range"] {
  accent-color: var(--accent);
  cursor: pointer;
  padding: 0;
  margin: 0;
  height: 24px;
}
input[type="color"] {
  padding: 2px;
  width: 46px;
  height: 34px;
  cursor: pointer;
}
input[aria-invalid="true"] {
  border-color: #f6a49a;
}
@media (max-width: 670px) {
  .image-tools {
    grid-template-columns: minmax(0, 1fr);
    gap: 12px;
  }
  .canvas img {
    max-height: 135px;
  }
}
</style>
