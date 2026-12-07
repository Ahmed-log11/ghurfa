/**
 * google-gsi.d.ts
 *
 * Owner: Ahmed
 * Purpose: the small part of Google Identity Services (https://accounts.google.com/gsi/client)
 * that components/auth/Auth.tsx uses. No npm package; the script is loaded at runtime.
 */

declare namespace google.accounts.id {
  type CredentialResponse = { credential: string; select_by?: string };

  function initialize(config: {
    client_id: string;
    callback: (res: CredentialResponse) => void;
    ux_mode?: 'popup' | 'redirect';
    auto_select?: boolean;
  }): void;

  function renderButton(
    parent: HTMLElement,
    options: {
      type?: 'standard' | 'icon';
      theme?: 'outline' | 'filled_blue' | 'filled_black';
      size?: 'large' | 'medium' | 'small';
      text?: 'signin_with' | 'signup_with' | 'continue_with' | 'signin';
      shape?: 'rectangular' | 'pill' | 'circle' | 'square';
      logo_alignment?: 'left' | 'center';
      width?: number;
      locale?: string;
    },
  ): void;
}

interface Window {
  google?: typeof google;
}
