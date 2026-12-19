import { api } from "@/lib/api.js";

const CHUNK = 2 * 1024 * 1024;

export const join = (directory, name) => `${directory === "/" ? "" : directory}/${name}`;
export const parentOf = (path) => path.slice(0, path.lastIndexOf("/")) || "/";
export const nameOf = (path) => path.slice(path.lastIndexOf("/") + 1);
export const query = (params) => new URLSearchParams(params).toString();

export const list = (path) => api.get(`/api/files/list?${query({ path })}`);

function uploadId() {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, "0")).join("");
}

/** Send a file in pieces, then move it into place. Cleans up after a failure. */
export async function upload(parent, file, overwrite, onProgress) {
  const params = { parent, name: file.name, upload_id: uploadId() };
  let offset = 0;
  try {
    do {
      const piece = file.slice(offset, offset + CHUNK);
      await api.post(`/api/files/upload/chunk?${query({ ...params, offset })}`, piece);
      offset += piece.size;
      onProgress(file.size ? offset / file.size : 1);
    } while (offset < file.size);
    await api.post("/api/files/upload/finish", { ...params, size: file.size, overwrite });
  } catch (error) {
    await api.post("/api/files/upload/abort", { ...params, size: file.size }).catch(() => {});
    throw error;
  }
}
