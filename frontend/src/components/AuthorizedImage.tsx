import { useEffect, useState, type ImgHTMLAttributes } from "react";
import { apiFetchBlob, apiUrl, PRIVATE_WORKSPACE } from "../api/client";

type Props = Omit<ImgHTMLAttributes<HTMLImageElement>, "src"> & {
  src?: string | null;
};

export function AuthorizedImage({ src, alt, ...props }: Props) {
  const [objectUrl, setObjectUrl] = useState<string>();
  const [error, setError] = useState<string>();
  const protectedMedia = PRIVATE_WORKSPACE && src?.startsWith("/api/media/");

  useEffect(() => {
    if (!protectedMedia || !src) {
      setObjectUrl(undefined);
      setError(undefined);
      return;
    }

    const controller = new AbortController();
    let url: string | undefined;
    setObjectUrl(undefined);
    setError(undefined);
    void apiFetchBlob(src, controller.signal)
      .then((blob) => {
        if (!blob.type.toLowerCase().startsWith("image/")) {
          throw new Error(`GeoSearch expected an image response but received ${blob.type || "no content type"}.`);
        }
        url = URL.createObjectURL(blob);
        setObjectUrl(url);
      })
      .catch((reason: unknown) => {
        if (!controller.signal.aborted) {
          setError(reason instanceof Error ? reason.message : String(reason));
        }
      });

    return () => {
      controller.abort();
      if (url) URL.revokeObjectURL(url);
    };
  }, [protectedMedia, src]);

  if (!src) return null;
  if (!protectedMedia) {
    return <img {...props} alt={alt} src={src.startsWith("/") ? apiUrl(src) : src} />;
  }
  if (error) {
    return (
      <div
        className="image-preview-status"
        role="img"
        aria-label={`${alt || "Image"} preview unavailable`}
        title={error}
      >
        Preview unavailable
      </div>
    );
  }
  if (!objectUrl) {
    return (
      <div className="image-preview-status" role="status">
        Loading preview…
      </div>
    );
  }
  return <img {...props} alt={alt} src={objectUrl} />;
}
