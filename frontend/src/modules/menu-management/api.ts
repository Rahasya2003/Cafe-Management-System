import { apiRequest } from "@/shared/api/client";

export interface ModifierDto {
  id: string;
  name: string;
  price_delta: string;
  is_available: boolean;
  sort_order: number;
}

export interface ModifierGroupDto {
  id: string;
  name: string;
  selection_type: "SINGLE" | "MULTIPLE";
  is_required: boolean;
  min_select: number;
  max_select: number;
  sort_order: number;
  modifiers: ModifierDto[];
}

export interface MenuItemDto {
  id: string;
  category_id: string;
  category_name: string;
  name: string;
  description: string | null;
  price: string;
  tax_rate_bps: number;
  image_url: string | null;
  prep_notes: string | null;
  is_veg: boolean;
  is_available: boolean;
  is_hidden: boolean;
  archived_at: string | null;
  sort_order: number;
  modifier_groups: ModifierGroupDto[];
}

export interface CategoryDto {
  id: string;
  name: string;
  slug: string;
  description: string | null;
  sort_order: number;
  is_active: boolean;
  archived_at: string | null;
}

export const menuAdminApi = {
  listCategories: () => apiRequest<CategoryDto[]>("/menu-admin/categories"),
  createCategory: (body: { name: string; description?: string; sort_order?: number }) =>
    apiRequest<CategoryDto>("/menu-admin/categories", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  archiveCategory: (id: string) =>
    apiRequest<CategoryDto>(`/menu-admin/categories/${id}`, { method: "DELETE" }),

  listItems: () => apiRequest<MenuItemDto[]>("/menu-admin/items"),
  createItem: (body: {
    category_id: string;
    name: string;
    description?: string;
    price: string;
    tax_rate_bps?: number;
    prep_notes?: string;
    is_veg: boolean;
    is_available: boolean;
    is_hidden: boolean;
  }) =>
    apiRequest<MenuItemDto>("/menu-admin/items", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  updateItem: (
    id: string,
    body: Partial<{
      category_id: string;
      name: string;
      description: string | null;
      price: string;
      is_veg: boolean;
      is_available: boolean;
      is_hidden: boolean;
    }>
  ) =>
    apiRequest<MenuItemDto>(`/menu-admin/items/${id}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  archiveItem: (id: string) =>
    apiRequest<MenuItemDto>(`/menu-admin/items/${id}`, { method: "DELETE" }),
  uploadImage: (id: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return apiRequest<MenuItemDto>(`/menu-admin/items/${id}/image`, {
      method: "POST",
      body: form,
    });
  },
  removeImage: (id: string) =>
    apiRequest<MenuItemDto>(`/menu-admin/items/${id}/image`, { method: "DELETE" }),
};
