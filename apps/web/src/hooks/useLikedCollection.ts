import { useEffect, useState } from "react";
import { t, type MessageKey } from "@/i18n";
import { addToLibrary, removeFromLibrary, trackFromDto, type TrackDto } from "@/lib/api";
import type { Track } from "@/lib/types";
import { toast } from "@/stores/toast";

export function useLikedCollection(
  load: () => Promise<TrackDto[]>,
  errorMessageKey: MessageKey,
): {
  tracks: Track[];
  loading: boolean;
  toggleLike: (track: Track) => void;
} {
  const [tracks, setTracks] = useState<Track[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    void load()
      .then((data) => {
        if (!cancelled) setTracks(data.map(trackFromDto));
      })
      .catch(() => {
        if (!cancelled) toast({ title: t(errorMessageKey), variant: "error" });
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [errorMessageKey, load]);

  const toggleLike = (track: Track) => {
    const nextLiked = !track.liked;
    const action = nextLiked ? addToLibrary(track.id) : removeFromLibrary(track.id);
    void action
      .then(() => {
        setTracks((previous) =>
          previous.map((item) => (item.id === track.id ? { ...item, liked: nextLiked } : item)),
        );
        toast({ title: nextLiked ? t("library.added") : t("library.removed") });
      })
      .catch(() => {
        toast({ title: t(errorMessageKey), variant: "error" });
      });
  };

  return { tracks, loading, toggleLike };
}
