import {
  CircleCheck, CircleX, ListOrdered, MapPin, Plus, ReceiptText, Search, ShoppingCart, Trash2, User, UtensilsCrossed, Wrench,
  type LucideIcon,
} from 'lucide-react'

const ICONS: Record<string, LucideIcon> = {
  search_restaurants: Search,
  get_menu: UtensilsCrossed,
  add_to_cart: Plus,
  view_cart: ShoppingCart,
  update_cart_item: ShoppingCart,
  remove_from_cart: Trash2,
  clear_cart: Trash2,
  preview_order: ReceiptText,
  place_order: CircleCheck,
  track_order: MapPin,
  cancel_order: CircleX,
  get_profile: User,
  list_orders: ListOrdered,
}

export const toolIcon = (name: string): LucideIcon => ICONS[name] ?? Wrench
