import { AudioWaveform } from "lucide-react";
import { TrackCollection } from "@/components/ui/TrackCollection";
import { EmptyState } from "@/components/ui/EmptyState";
import { Skeleton } from "@/components/ui/Skeleton";
import { useLikedCollection } from "@/hooks/useLikedCollection";
import { t } from "@/i18n";
import { listNewReleases } from "@/lib/api";

export function WavePage() {
  const { tracks, loading, toggleLike } = useLikedCollection(listNewReleases, "wave.error");

  return (
    <section className="space-y-6">
      <h1 className="text-2xl font-bold tracking-tight">{t("page.wave.title")}</h1>

      {loading ? (
        <div className="flex flex-col gap-2">
          {Array.from({ length: 6 }).map((_, item) => (
            <Skeleton key={item} className="h-14 w-full" />
          ))}
        </div>
      ) : tracks.length === 0 ? (
        <EmptyState
          icon={AudioWaveform}
          title={t("empty.wave.title")}
          description={t("empty.wave.description")}
          className="min-h-[50vh] justify-center"
        />
      ) : (
        <div className="space-y-3">
          <div>
            <h2 className="text-lg font-semibold">{t("wave.newReleases")}</h2>
            <p className="text-muted-foreground mt-1 text-sm">{t("wave.newReleasesHint")}</p>
          </div>
          <TrackCollection tracks={tracks} onToggleLike={toggleLike} />
        </div>
      )}
    </section>
  );
}
