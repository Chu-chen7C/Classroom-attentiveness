const IMAGE_EXTENSIONS = ['.jpg', '.jpeg', '.png', '.webp', '.bmp'];

export function isExcelFile(file: File): boolean {
  const lower = file.name.toLowerCase();
  return lower.endsWith('.xlsx') || lower.endsWith('.xlsm');
}

export function isImageFile(file: File): boolean {
  const lower = file.name.toLowerCase();
  if (file.type.startsWith('image/')) {
    return true;
  }
  return IMAGE_EXTENSIONS.some((ext) => lower.endsWith(ext));
}

export function partitionImportFiles(files: File[]): { excels: File[]; images: File[] } {
  const excels: File[] = [];
  const images: File[] = [];
  for (const f of files) {
    if (isExcelFile(f)) {
      excels.push(f);
    } else if (isImageFile(f)) {
      images.push(f);
    }
  }
  return { excels, images };
}
