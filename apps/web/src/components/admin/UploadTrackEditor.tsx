import { ImagePlus, Music2, Save, Trash2, Upload, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/Button";
import { t } from "@/i18n";
import { deleteUpload, publishUpload, updateUpload, type TrackDto } from "@/lib/api";
import { cn } from "@/lib/cn";
import { toast } from "@/stores/toast";

type BusyAction = "save" | "publish" | "delete" | null;

const inputClass =
  "w-full rounded-md border border-input bg-muted px-3 py-2 text-sm text-foreground " +
  "placeholder-muted-foreground outline-none transition-colors focus:border-ring disabled:opacity-60";

export interface UploadTrackEditorProps {
  track: TrackDto;
  onUpdated: (track: TrackDto) => void;
  onDeleted: (id: string) => void;
}

export function UploadTrackEditor({ track, onUpdated, onDeleted }: UploadTrackEditorProps) {
  const [title, setTitle] = useState(track.title);
  const [artist, setArtist] = useState(track.artist);
  const [coverFile, setCoverFile] = useState<File | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [removeCover, setRemoveCover] = useState(false);
  const [busy, setBusy] = useState<BusyAction>(null);
  const coverInputRef = useRef<HTMLInputElement | null>(null);

  const isDraft = track.published_at === null;
  const coverSrc = previewUrl ?? (removeCover ? null : track.cover_url);
  const titleTrimmed = title.trim();
  const artistTrimmed = artist.trim();
  const removeExistingCover = removeCover && coverFile === null && track.cover_url !== null;
  const dirty =
    titleTrimmed !== track.title ||
    artistTrimmed !== track.artist ||
    coverFile !== null ||
    removeExistingCover;

  useEffect(() => {
    return () => {
      if (previewUrl !== null) URL.revokeObjectURL(previewUrl);
    };
  }, [previewUrl]);

  const applySaved = (saved: TrackDto) => {
    setTitle(saved.title);
    setArtist(saved.artist);
    setCoverFile(null);
    setPreviewUrl(null);
    setRemoveCover(false);
    if (coverInputRef.current !== null) coverInputRef.current.value = "";
    onUpdated(saved);
  };

  const validateFields = (): boolean => {
    if (titleTrimmed === "") {
      toast({ title: t("admin.track.titleRequired"), variant: "error" });
      return false;
    }
    if (artistTrimmed === "") {
      toast({ title: t("admin.track.artistRequired"), variant: "error" });
      return false;
    }
    return true;
  };

  const saveChanges = (): Promise<TrackDto> =>
    updateUpload(track.id, {
      title: titleTrimmed,
      artist: artistTrimmed,
      cover: coverFile ?? undefined,
      removeCover: removeExistingCover,
    });

  const handleSave = async (): Promise<void> => {
    if (!validateFields()) return;
    setBusy("save");
    try {
      const saved = await saveChanges();
      applySaved(saved);
      toast({ title: t("admin.track.saved"), variant: "success" });
    } catch {
      toast({ title: t("admin.track.error"), variant: "error" });
    } finally {
      setBusy(null);
    }
  };

  const handlePublish = async (): Promise<void> => {
    if (!validateFields()) return;
    setBusy("publish");
    try {
      // The editor may contain unsaved fields/cover: persist them before publication.
      const saved = await saveChanges();
      applySaved(saved);
      const published = await publishUpload(track.id);
      applySaved(published);
      toast({ title: t("admin.track.publishedToast"), variant: "success" });
    } catch {
      toast({ title: t("admin.track.publishError"), variant: "error" });
    } finally {
      setBusy(null);
    }
  };

  const handleDelete = async (): Promise<void> => {
    if (!window.confirm(t("admin.track.deleteConfirm"))) return;
    setBusy("delete");
    try {
      await deleteUpload(track.id);
      onDeleted(track.id);
      toast({ title: t("admin.track.deleted") });
    } catch {
      toast({ title: t("admin.track.deleteError"), variant: "error" });
    } finally {
      setBusy(null);
    }
  };

  const disabled = busy !== null;

  return (
    <article className="glass border-border/50 rounded-lg border p-4">
      <div className="flex flex-col gap-4 sm:flex-row">
        <div className="flex w-full shrink-0 flex-col gap-2 sm:w-32">
          <div className="bg-muted relative flex aspect-square w-28 items-center justify-center overflow-hidden rounded-lg">
            {coverSrc !== null ? (
              <img src={coverSrc} alt={t("admin.track.cover")} className="size-full object-cover" />
            ) : (
              <Music2 className="text-muted-foreground size-8" aria-hidden />
            )}
          </div>
          <input
            ref={coverInputRef}
            type="file"
            accept="image/jpeg,image/png,image/webp"
            className="hidden"
            onChange={(event) => {
              const file = event.target.files?.[0];
              if (file === undefined) return;
              setCoverFile(file);
              setPreviewUrl(URL.createObjectURL(file));
              setRemoveCover(false);
            }}
          />
          <Button
            variant="outline"
            size="sm"
            disabled={disabled}
            onClick={() => {
              coverInputRef.current?.click();
            }}
          >
            <ImagePlus className="size-4" aria-hidden />
            {t("admin.track.replaceCover")}
          </Button>
          {coverSrc !== null ? (
            <Button
              variant="ghost"
              size="sm"
              disabled={disabled}
              onClick={() => {
                setCoverFile(null);
                setPreviewUrl(null);
                setRemoveCover(true);
                if (coverInputRef.current !== null) coverInputRef.current.value = "";
              }}
            >
              <X className="size-4" aria-hidden />
              {t("admin.track.removeCover")}
            </Button>
          ) : null}
        </div>

        <div className="min-w-0 flex-1 space-y-3">
          <div className="flex flex-wrap items-center gap-2">
            <span
              className={cn(
                "rounded-full border px-2 py-0.5 text-xs",
                isDraft
                  ? "border-amber-400/30 text-amber-300"
                  : "border-emerald-400/30 text-emerald-300",
              )}
            >
              {isDraft ? t("admin.track.draft") : t("admin.track.published")}
            </span>
            {track.published_at !== null ? (
              <span className="text-muted-foreground text-xs">
                {t("admin.track.publishedAt")}:{" "}
                {new Date(track.published_at).toLocaleDateString("ru-RU")}
              </span>
            ) : null}
          </div>

          <div className="grid gap-3 md:grid-cols-2">
            <label className="block space-y-1.5">
              <span className="text-muted-foreground text-sm">{t("admin.track.title")}</span>
              <input
                type="text"
                value={title}
                maxLength={512}
                disabled={disabled}
                onChange={(event) => {
                  setTitle(event.target.value);
                }}
                className={inputClass}
              />
            </label>
            <label className="block space-y-1.5">
              <span className="text-muted-foreground text-sm">{t("admin.track.artist")}</span>
              <input
                type="text"
                value={artist}
                maxLength={512}
                disabled={disabled}
                onChange={(event) => {
                  setArtist(event.target.value);
                }}
                className={inputClass}
              />
            </label>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant="secondary"
              size="sm"
              disabled={disabled || !dirty}
              onClick={() => {
                void handleSave();
              }}
            >
              <Save className="size-4" aria-hidden />
              {busy === "save" ? t("admin.track.saving") : t("admin.track.save")}
            </Button>
            {isDraft ? (
              <Button
                size="sm"
                disabled={disabled}
                onClick={() => {
                  void handlePublish();
                }}
              >
                <Upload className="size-4" aria-hidden />
                {busy === "publish" ? t("admin.track.publishing") : t("admin.track.publish")}
              </Button>
            ) : null}
            <Button
              variant="outline"
              size="sm"
              disabled={disabled}
              className="border-destructive/40 text-destructive hover:bg-destructive/10"
              onClick={() => {
                void handleDelete();
              }}
            >
              <Trash2 className="size-4" aria-hidden />
              {busy === "delete" ? t("admin.track.deleting") : t("admin.track.delete")}
            </Button>
          </div>
        </div>
      </div>
    </article>
  );
}
