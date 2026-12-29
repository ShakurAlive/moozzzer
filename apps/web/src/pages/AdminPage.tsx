import { KeyRound, Music2, Plus, Upload, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { UploadTrackEditor } from "@/components/admin/UploadTrackEditor";
import { Button } from "@/components/ui/Button";
import { EmptyState } from "@/components/ui/EmptyState";
import { Skeleton } from "@/components/ui/Skeleton";
import { t } from "@/i18n";
import {
  MAX_UPLOAD_BATCH,
  createInvite,
  listAdminUploads,
  listInvites,
  revokeInvite,
  uploadTracks,
  type InviteCreatedDto,
  type InviteDto,
  type TrackDto,
  type UploadFailureDto,
} from "@/lib/api";
import { toast } from "@/stores/toast";

function uploadFailureLabel(code: string): string {
  if (code === "unsupported_media_type") return t("admin.upload.error.unsupported");
  if (code === "file_too_large") return t("admin.upload.error.tooLarge");
  if (code === "empty_file") return t("admin.upload.error.empty");
  return t("admin.upload.error.unknown");
}

export function AdminPage() {
  const [invites, setInvites] = useState<InviteDto[]>([]);
  const [loading, setLoading] = useState(true);
  const [created, setCreated] = useState<InviteCreatedDto | null>(null);

  const [uploads, setUploads] = useState<TrackDto[]>([]);
  const [uploadsLoading, setUploadsLoading] = useState(true);
  const [files, setFiles] = useState<File[]>([]);
  const [uploading, setUploading] = useState(false);
  const [uploadErrors, setUploadErrors] = useState<UploadFailureDto[]>([]);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    let cancelled = false;
    void listInvites()
      .then((data) => {
        if (!cancelled) setInvites(data);
      })
      .catch(() => {
        if (!cancelled) toast({ title: t("admin.invites.error"), variant: "error" });
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    void listAdminUploads()
      .then((data) => {
        if (!cancelled) setUploads(data);
      })
      .catch(() => {
        if (!cancelled) toast({ title: t("uploads.error"), variant: "error" });
      })
      .finally(() => {
        if (!cancelled) setUploadsLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const reloadInvites = () => {
    void listInvites()
      .then(setInvites)
      .catch(() => {
        toast({ title: t("admin.invites.error"), variant: "error" });
      });
  };

  const handleCreate = () => {
    void createInvite()
      .then((invite) => {
        setCreated(invite);
        reloadInvites();
      })
      .catch(() => {
        toast({ title: t("admin.invites.error"), variant: "error" });
      });
  };

  const handleRevoke = (id: string) => {
    void revokeInvite(id)
      .then(reloadInvites)
      .catch(() => {
        toast({ title: t("admin.invites.error"), variant: "error" });
      });
  };

  const clearSelectedFiles = () => {
    setFiles([]);
    setUploadErrors([]);
    if (fileInputRef.current !== null) fileInputRef.current.value = "";
  };

  const handleUpload = async (): Promise<void> => {
    if (files.length === 0) return;
    setUploading(true);
    setUploadErrors([]);
    try {
      const result = await uploadTracks(files);
      setUploads((previous) => [...result.uploaded, ...previous]);
      clearSelectedFiles();
      setUploadErrors(result.errors);
      if (result.uploaded.length > 0) {
        toast({
          title: t("admin.upload.success"),
          description: t("admin.upload.successHint"),
          variant: "success",
        });
      }
      if (result.errors.length > 0) {
        toast({ title: t("admin.upload.partial"), variant: "error" });
      }
    } catch {
      toast({ title: t("admin.upload.error"), variant: "error" });
    } finally {
      setUploading(false);
    }
  };

  const handleUpdated = (updated: TrackDto) => {
    setUploads((previous) => previous.map((item) => (item.id === updated.id ? updated : item)));
  };

  const handleDeleted = (id: string) => {
    setUploads((previous) => previous.filter((item) => item.id !== id));
  };

  const statusLabel = (invite: InviteDto): string => {
    if (invite.revoked_at !== null) return t("admin.invites.revoked");
    if (invite.used_at !== null) return t("admin.invites.used");
    return t("admin.invites.active");
  };

  const drafts = uploads.filter((track) => track.published_at === null);
  const published = uploads
    .filter((track) => track.published_at !== null)
    .sort((a, b) => (b.published_at ?? "").localeCompare(a.published_at ?? ""));

  return (
    <section className="space-y-8">
      <h1 className="text-2xl font-bold tracking-tight">{t("page.admin.title")}</h1>

      <div className="space-y-3">
        <div className="flex items-center justify-between gap-4">
          <h2 className="text-lg font-semibold">{t("admin.invites.title")}</h2>
          <Button onClick={handleCreate}>
            <Plus className="size-4" aria-hidden />
            {t("admin.invites.create")}
          </Button>
        </div>

        {created !== null ? (
          <div className="glass border-border/50 rounded-md border p-4">
            <p className="text-muted-foreground text-sm">{t("admin.invites.code")}</p>
            <p className="text-foreground mt-1 font-mono text-lg tracking-wider">{created.code}</p>
          </div>
        ) : null}

        {loading ? (
          <Skeleton className="h-10 w-full" />
        ) : invites.length === 0 ? (
          <EmptyState icon={KeyRound} title={t("admin.invites.empty")} className="min-h-[20vh]" />
        ) : (
          <ul className="flex flex-col gap-1">
            {invites.map((invite) => (
              <li
                key={invite.id}
                className="hover:bg-muted flex items-center gap-3 rounded-md px-3 py-2"
              >
                <span className="font-mono text-sm">{invite.id.slice(0, 8)}…</span>
                <span className="text-muted-foreground text-xs">{statusLabel(invite)}</span>
                <span className="text-muted-foreground flex-1 text-right text-xs">
                  {t("admin.invites.expires")}: {new Date(invite.expires_at).toLocaleString()}
                </span>
                <button
                  type="button"
                  onClick={() => {
                    handleRevoke(invite.id);
                  }}
                  disabled={invite.revoked_at !== null || invite.used_at !== null}
                  className="text-muted-foreground hover:text-destructive rounded-md p-1 transition-colors disabled:opacity-40"
                  aria-label={t("admin.invites.revoke")}
                >
                  <X className="size-4" aria-hidden />
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="space-y-3">
        <h2 className="text-lg font-semibold">{t("admin.upload.title")}</h2>
        <p className="text-muted-foreground max-w-2xl text-sm">{t("admin.upload.hint")}</p>
        <input
          ref={fileInputRef}
          type="file"
          multiple
          accept="audio/*,.mp3,.m4a,.mp4,.flac,.opus,.ogg,.wav"
          onChange={(event) => {
            const selected = Array.from(event.target.files ?? []);
            if (selected.length > MAX_UPLOAD_BATCH) {
              toast({ title: t("admin.upload.tooMany"), variant: "error" });
              clearSelectedFiles();
              return;
            }
            setFiles(selected);
            setUploadErrors([]);
          }}
          className="hidden"
        />
        <div className="flex flex-wrap items-center gap-3">
          <Button
            variant="outline"
            disabled={uploading}
            onClick={() => {
              fileInputRef.current?.click();
            }}
          >
            <Upload className="size-4" aria-hidden />
            {t("admin.upload.choose")}
          </Button>
          {files.length > 0 ? (
            <Button
              disabled={uploading}
              onClick={() => {
                void handleUpload();
              }}
            >
              <Upload className="size-4" aria-hidden />
              {uploading
                ? t("admin.upload.uploading")
                : `${t("admin.upload.submit")} (${String(files.length)})`}
            </Button>
          ) : null}
          {files.length > 0 ? (
            <Button variant="ghost" disabled={uploading} onClick={clearSelectedFiles}>
              {t("admin.upload.clear")}
            </Button>
          ) : null}
        </div>

        {files.length > 0 ? (
          <div className="glass border-border/50 rounded-md border p-3">
            <p className="text-muted-foreground text-xs">
              {t("admin.upload.selected")}: {files.length}
            </p>
            <ul className="mt-2 flex flex-col gap-1">
              {files.map((file) => (
                <li
                  key={`${file.name}-${String(file.size)}-${String(file.lastModified)}`}
                  className="truncate text-sm"
                >
                  {file.name}
                </li>
              ))}
            </ul>
          </div>
        ) : null}

        {uploadErrors.length > 0 ? (
          <ul className="text-destructive space-y-1 text-sm" role="alert">
            {uploadErrors.map((error) => (
              <li key={`${error.filename}-${error.code}`}>
                {error.filename}: {uploadFailureLabel(error.code)}
              </li>
            ))}
          </ul>
        ) : null}
      </div>

      <div className="space-y-3">
        <h2 className="text-lg font-semibold">{t("admin.drafts.title")}</h2>
        {uploadsLoading ? (
          <div className="flex flex-col gap-3">
            <Skeleton className="h-40 w-full" />
            <Skeleton className="h-40 w-full" />
          </div>
        ) : drafts.length === 0 ? (
          <EmptyState
            icon={Upload}
            title={t("admin.drafts.empty")}
            description={t("admin.drafts.emptyHint")}
            className="min-h-[20vh]"
          />
        ) : (
          <div className="flex flex-col gap-3">
            {drafts.map((track) => (
              <UploadTrackEditor
                key={track.id}
                track={track}
                onUpdated={handleUpdated}
                onDeleted={handleDeleted}
              />
            ))}
          </div>
        )}
      </div>

      <div className="space-y-3">
        <h2 className="text-lg font-semibold">{t("admin.published.title")}</h2>
        {uploadsLoading ? (
          <Skeleton className="h-40 w-full" />
        ) : published.length === 0 ? (
          <EmptyState
            icon={Music2}
            title={t("admin.published.empty")}
            description={t("admin.published.emptyHint")}
            className="min-h-[20vh]"
          />
        ) : (
          <div className="flex flex-col gap-3">
            {published.map((track) => (
              <UploadTrackEditor
                key={track.id}
                track={track}
                onUpdated={handleUpdated}
                onDeleted={handleDeleted}
              />
            ))}
          </div>
        )}
      </div>
    </section>
  );
}
