import { Upload } from "lucide-react";
import { TrackCollection } from "@/components/ui/TrackCollection";
import { EmptyState } from "@/components/ui/EmptyState";
import { Skeleton } from "@/components/ui/Skeleton";
import { useLikedCollection } from "@/hooks/useLikedCollection";
import { t } from "@/i18n";
import { listUploadedTracks } from "@/lib/api";

export function UploadsPage() {
  const { tracks, loading, toggleLike } = useLikedCollection(listUploadedTracks, "uploads.error");

  return (
    <section className="space-y-6">
      <header>
        <h1 className="text-2xl font-bold tracking-tight">{t("page.uploads.title")}</h1>
        <p className="text-muted-foreground mt-1 text-sm">{t("uploads.subtitle")}</p>
      </header>

      {loading ? (
        <div className="flex flex-col gap-2">
          {Array.from({ length: 6 }).map((_, item) => (
            <Skeleton key={item} className="h-14 w-full" />
          ))}
        </div>
      ) : tracks.length === 0 ? (
        <EmptyState
          icon={Upload}
          title={t("empty.uploads.title")}
          description={t("empty.uploads.description")}
          className="min-h-[50vh] justify-center"
        />
      ) : (
        <TrackCollection tracks={tracks} onToggleLike={toggleLike} />
      )}
    </section>
  );
}
