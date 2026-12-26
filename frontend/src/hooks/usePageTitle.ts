import { useEffect } from 'react'

/** The browser tab's title: "My orders | Twiggy Genie". */
export function usePageTitle(title?: string) {
  useEffect(() => {
    document.title = title ? `${title} | Twiggy Genie` : 'Twiggy Genie'
  }, [title])
}
