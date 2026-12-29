import { TrackRow } from "@/components/ui/TrackRow";
import type { Track } from "@/lib/types";
import { usePlayerStore } from "@/stores/player";

export interface TrackCollectionProps {
  tracks: Track[];
  onToggleLike: (track: Track) => void;
}

export function TrackCollection({ tracks, onToggleLike }: TrackCollectionProps) {
  const playQueue = usePlayerStore((state) => state.playQueue);
  const queue = usePlayerStore((state) => state.queue);
  const index = usePlayerStore((state) => state.index);
  const isPlaying = usePlayerStore((state) => state.isPlaying);

  return (
    <div className="flex flex-col gap-1">
      {tracks.map((track, trackIndex) => (
        <TrackRow
          key={track.id}
          track={track}
          liked={track.liked}
          isActive={queue[index]?.id === track.id}
          isPlaying={isPlaying && queue[index]?.id === track.id}
          onPlay={() => {
            playQueue(tracks, trackIndex);
          }}
          onLike={() => {
            onToggleLike(track);
          }}
        />
      ))}
    </div>
  );
}
